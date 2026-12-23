"""Search Console and Baidu operations. Without a command, only read the local archive."""

import argparse
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import quote
from xml.etree import ElementTree

import requests

from db import DB_PATH
from editorial import TOPICS, daily_candidates, matching_topics
from seo import DOMAIN, ORIGIN, is_public

SITEMAP = ORIGIN + '/sitemap.xml'
GSC_DOMAIN = 'sc-domain:' + DOMAIN
GOOGLE_API = 'https://www.googleapis.com/webmasters/v3/sites/'
BAIDU_API = 'https://data.zz.baidu.com/urls'
TIMEOUT = (5, 20)


def local_plan():
    with sqlite3.connect(Path(DB_PATH).as_uri() + '?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        history = [r for r in db.execute('SELECT * FROM articles ORDER BY id DESC') if is_public(r)]
    print(f'正式文章 {len(history)} 篇，重复正文 {len(history) - len({r["content"] for r in history})} 篇')
    for label, (topic, backup) in zip(('P0', 'P1', '行业'), daily_candidates(history)):
        print(f'{label} · {topic} · {TOPICS[topic][1]} · 备选 {backup}')
    print(SITEMAP)


def google_session(read_only):
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account

    scope = 'https://www.googleapis.com/auth/webmasters' + ('.readonly' if read_only else '')
    credentials = service_account.Credentials.from_service_account_info(
        json.loads(os.environ['GSC_SERVICE_ACCOUNT_JSON']), scopes=[scope])
    return AuthorizedSession(credentials)


def google_site():
    site = os.getenv('GSC_PROPERTY') or ORIGIN + '/'
    if site not in (GSC_DOMAIN, ORIGIN + '/'):
        raise ValueError('GSC_PROPERTY')
    return GOOGLE_API + quote(site, safe='')


def check_response(response):
    if not 200 <= response.status_code < 300:
        # Never include a request URL or authorization values in build output.
        raise RuntimeError(f'平台返回 HTTP {response.status_code}')
    return response


def public_urls():
    response = check_response(requests.get(SITEMAP, timeout=TIMEOUT, allow_redirects=False))
    root = ElementTree.fromstring(response.content)
    urls = {e.text for e in root.findall('{*}url/{*}loc')}
    if ORIGIN + '/' not in urls or any(not u or not u.startswith(ORIGIN + '/') for u in urls):
        raise RuntimeError('正式站点地图缺少首页或含其他域名')
    return urls


def sync_google(session, submit):
    endpoint = google_site() + '/sitemaps/' + quote(SITEMAP, safe='')
    status = session.get(endpoint, timeout=TIMEOUT)
    if status.status_code == 404 and submit:
        public_urls()
        check_response(session.put(endpoint, timeout=TIMEOUT))
        print('Google 已接收站点地图，等待处理')
        return
    data = check_response(status).json()
    errors = int(data.get('errors', 0))
    print(f"Google 站点地图待处理 {bool(data.get('isPending'))}，错误 {errors}，警告 {int(data.get('warnings', 0))}")
    if errors:
        raise RuntimeError('请在 Search Console 中检查站点地图错误')


def topic_metrics(session):
    # Only send aggregated performance by known topic to the planner.
    end = date.today() - timedelta(days=3)
    payload = {
        'startDate': (end - timedelta(days=27)).isoformat(), 'endDate': end.isoformat(),
        'dimensions': ['query'], 'type': 'web', 'rowLimit': 25000,
        'dimensionFilterGroups': [{'filters': [
            {'dimension': 'page', 'operator': 'includingRegex', 'expression': '^' + re.escape(ORIGIN) + '/'}
        ]}],
    }
    result = check_response(session.post(google_site() + '/searchAnalytics/query',
                                         json=payload, timeout=TIMEOUT)).json()
    report = {}
    for row in result.get('rows', []):
        query = row['keys'][0]
        for topic in matching_topics(query):
            item = report.setdefault(topic, dict(impressions=0, clicks=0, position=0))
            impressions = int(row['impressions'])
            item['impressions'] += impressions
            item['clicks'] += int(row['clicks'])
            item['position'] += row['position'] * impressions
    for item in report.values():
        item['position'] = round(item['position'] / max(1, item['impressions']), 2)
    return report


ARTICLE_URL = re.compile(re.escape(ORIGIN) + r'/article/([1-9]\d*)')
BEIJING = timezone(timedelta(hours=8))


def baidu_candidates(live):
    # The public article listing uses descending numeric IDs.
    articles = sorted((int(match[1]), url) for url in live
                      if (match := ARTICLE_URL.fullmatch(url)))
    return [ORIGIN + path for path in ('/product-intro', '/articles')] + [
        url for _, url in reversed(articles)]


def baidu_history(path):
    # Fail closed if the progress branch was not checked out or is damaged.
    seen = {}
    with path.open(encoding='utf-8') as f:
        for line in f:
            day, url = line.rstrip('\n').split('\t')
            # Earlier submissions remain in the same history after the domain change.
            if not url.startswith((ORIGIN + '/', 'https://yiyufish.com/')) or url in seen:
                raise RuntimeError('百度推送记录无效，请检查记录分支')
            seen[url] = date.fromisoformat(day)
    if not seen:
        raise RuntimeError('缺少百度推送记录，已停止本次提交')
    return seen


def push_one(url, token, allow_http):
    if not url.startswith(ORIGIN + '/'):
        raise ValueError('仅允许推送当前主域名的网址')
    # HTTP is an explicit choice for this provider. Never follow redirects.
    endpoint = BAIDU_API.replace('https://', 'http://') if allow_http else BAIDU_API
    response = requests.post(endpoint + '?site=' + ORIGIN + '&token=' + quote(token, safe=''),
                             data=url.encode(), headers={'Content-Type': 'text/plain'},
                             timeout=TIMEOUT, allow_redirects=False)
    if response.status_code == 400 and response.json().get('message') == 'over quota':
        return None
    result = check_response(response).json()
    if result.get('success') != 1 or type(result.get('remain')) is not int or result['remain'] < 0:
        raise RuntimeError('百度未确认接收，请检查站点、令牌和配额')
    return result['remain']


def submit_baidu(batch=None, *, history=None, allow_http=False, preview=False):
    daily = history is not None
    if daily:
        today = datetime.now(BEIJING).date()
        seen = baidu_history(history)
        limit = min(10, int(os.getenv('BAIDU_BATCH_LIMIT') or 10))
        if limit < 1:
            raise ValueError('BAIDU_BATCH_LIMIT')
        limit -= sum(day == today and url.startswith(ORIGIN + '/') for url, day in seen.items())
        if limit <= 0:
            print('已达到今日推送上限')
            return
        live = public_urls()
        urls = [url for url in baidu_candidates(live) if url in live and url not in seen]
    else:
        urls = list(dict.fromkeys(batch.read_text(encoding='utf-8').splitlines()))
        if not all(ARTICLE_URL.fullmatch(url) for url in urls):
            raise RuntimeError('待提交列表包含非本站中文文章')
        limit = int(os.getenv('BAIDU_BATCH_LIMIT') or 3)
        if limit < 1:
            raise ValueError('BAIDU_BATCH_LIMIT')
        live = public_urls() if urls else set()
    if not urls:
        print('暂无待提交网址')
        return
    token = os.getenv('BAIDU_PUSH_TOKEN', '').strip()
    if not preview and not token:
        raise ValueError('BAIDU_PUSH_TOKEN')

    accepted = 0
    for url in urls:
        if url not in live:
            continue
        page = requests.get(url, allow_redirects=False, timeout=TIMEOUT)
        if (page.status_code != 200 or f'rel="canonical" href="{url}"' not in page.text
                or 'content="noindex' in page.text.lower()
                or 'noindex' in page.headers.get('X-Robots-Tag', '').lower()):
            print(f'暂跳过未通过上线检查的网址 {url}')
            continue
        remaining = None
        if preview:
            print(f'候选网址 {url}')
        else:
            if daily and datetime.now(BEIJING).date() != today:
                break
            remaining = push_one(url, token, allow_http)
            if remaining is None:
                print('百度今日配额已用完')
                break
            if daily:
                with history.open('a', encoding='utf-8') as f:
                    f.write(f'{today}\t{url}\n')
            print(f'百度已接收 {url}，剩余配额 {remaining}')
        accepted += 1
        if accepted >= limit or remaining == 0:
            break
    if not daily and not preview and accepted != len(urls):
        raise RuntimeError(f'百度本批已接收 {accepted}/{len(urls)}，请核对已上线网址和配额')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', default='plan',
                        choices=['plan', 'google-status', 'google-sync', 'metrics', 'baidu'])
    parser.add_argument('--file', type=Path)
    parser.add_argument('--history', type=Path, help='按北京时间每日去重的推送记录')
    parser.add_argument('--allow-http', action='store_true', help='允许向百度 HTTP 接口明文发送令牌')
    parser.add_argument('--preview', action='store_true', help='只检查候选网址，不提交')
    args = parser.parse_args()
    if args.action == 'plan':
        local_plan()
    elif args.action == 'baidu':
        if bool(args.file) == bool(args.history):
            parser.error('请指定 --file 或 --history 其中一项')
        submit_baidu(args.file, history=args.history, allow_http=args.allow_http, preview=args.preview)
    else:
        with google_session(read_only=args.action != 'google-sync') as session:
            if args.action == 'metrics':
                data = json.dumps(topic_metrics(session), ensure_ascii=False, indent=2)
                if args.file:
                    args.file.write_text(data, encoding='utf-8')
                else:
                    print(data)
            else:
                sync_google(session, args.action == 'google-sync')


if __name__ == '__main__':
    try:
        main()
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    except Exception as exc:
        raise SystemExit(f'搜索服务操作未完成（{type(exc).__name__}），请检查授权、配置及网络') from None
