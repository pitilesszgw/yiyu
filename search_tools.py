"""Search Console and Baidu operations. Without a command, only read the local archive."""

import argparse
from datetime import date, timedelta
import json
import os
from pathlib import Path
import re
import sqlite3
from urllib.parse import quote
from xml.etree import ElementTree

import requests

from db import DB_PATH
from editorial import TOPICS, matches, plan_topics
from seo import ORIGIN, is_public

SITEMAP = ORIGIN + '/sitemap.xml'
DOMAIN = 'sc-domain:yiyufish.com'
GOOGLE_API = 'https://www.googleapis.com/webmasters/v3/sites/'
BAIDU_API = 'https://data.zz.baidu.com/urls'
TIMEOUT = (5, 20)


def local_plan():
    with sqlite3.connect(Path(DB_PATH).as_uri() + '?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        history = [r for r in db.execute('SELECT * FROM articles ORDER BY id DESC') if is_public(r)]
    print(f'正式文章 {len(history)} 篇，重复正文 {len(history) - len({r["content"] for r in history})} 篇')
    for topic in plan_topics(history, 3):
        print(f'{topic} · {TOPICS[topic][1]}')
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
    if site not in (DOMAIN, ORIGIN + '/'):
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
            {'dimension': 'page', 'operator': 'includingRegex', 'expression': r'^https://yiyufish\.com/'}
        ]}],
    }
    result = check_response(session.post(google_site() + '/searchAnalytics/query',
                                         json=payload, timeout=TIMEOUT)).json()
    report = {}
    for row in result.get('rows', []):
        query = row['keys'][0]
        for topic in TOPICS:
            if matches(topic, query):
                item = report.setdefault(topic, dict(impressions=0, clicks=0, position=0))
                impressions = int(row['impressions'])
                item['impressions'] += impressions
                item['clicks'] += int(row['clicks'])
                item['position'] += row['position'] * impressions
    for item in report.values():
        item['position'] = round(item['position'] / max(1, item['impressions']), 2)
    return report


def submit_baidu(batch):
    urls = list(dict.fromkeys(batch.read_text(encoding='utf-8').splitlines()))
    if not urls:
        print('本批没有新增中文文章')
        return
    if not all(re.fullmatch(re.escape(ORIGIN) + r'/article/[1-9]\d*', url) for url in urls):
        raise RuntimeError('待提交列表包含非本站中文文章')
    limit = int(os.getenv('BAIDU_BATCH_LIMIT') or 3)
    if limit < 1:
        raise ValueError('BAIDU_BATCH_LIMIT')
    token = os.environ['BAIDU_PUSH_TOKEN'].strip()
    if not token:
        raise ValueError('BAIDU_PUSH_TOKEN')
    live = public_urls()
    accepted = 0
    for url in urls[:limit]:
        if url not in live:
            continue
        page = requests.get(url, allow_redirects=False, timeout=TIMEOUT)
        if page.status_code != 200 or f'rel="canonical" href="{url}"' not in page.text or 'content="noindex' in page.text:
            continue
        # One URL per call so a low daily quota doesn't lose the entire batch.
        response = requests.post(BAIDU_API + '?site=' + ORIGIN + '&token=' + quote(token, safe=''),
                                 data=url.encode(), headers={'Content-Type': 'text/plain'},
                                 timeout=TIMEOUT, allow_redirects=False)
        result = check_response(response).json()
        if result.get('success') != 1:
            raise RuntimeError('百度未接收该网址，请检查站点归属和剩余配额')
        accepted += 1
        remaining = int(result['remain'])
        print(f'百度已接收 {url}，剩余配额 {remaining}')
        if remaining <= 0:
            break
    if accepted != len(urls):
        raise RuntimeError(f'百度本批已接收 {accepted}/{len(urls)}，请核对已上线网址和配额')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', default='plan',
                        choices=['plan', 'google-status', 'google-sync', 'metrics', 'baidu'])
    parser.add_argument('--file', type=Path)
    args = parser.parse_args()
    if args.action == 'plan':
        local_plan()
    elif args.action == 'baidu':
        if not args.file:
            parser.error('请用 --file 指定本次新增的中文链接列表')
        submit_baidu(args.file)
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
