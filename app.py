from flask import Flask, render_template, g, request, jsonify, Response, send_from_directory, abort, redirect
import os
import sqlite3
import re
import requests

app = Flask(__name__)
# Disable template caching during development
app.config['TEMPLATES_AUTO_RELOAD'] = True

# Add markdown rendering filter
import markdown
from threading import Thread
import schedule
import time
import sys
import os
sys.path.append(os.path.dirname(__file__))
from agent import generate_daily_articles
import seo
from brand import BRAND, COMPANY, english_brand
from douyin_parser import DouyinParseError, parse_douyin_video

app.jinja_env.globals.update(brand=BRAND, company=COMPANY, site_domain=seo.DOMAIN, site_origin=seo.ORIGIN)
# Only public verification tags belong in the generated HTML.
# Keep the public proof on builds that have no GitHub Actions variables.
app.config['BAIDU_SITE_VERIFICATION'] = 'codeva-Uan3pojQIM'
for name in ('GOOGLE_SITE_VERIFICATION', 'BAIDU_SITE_VERIFICATION'):
    value = os.getenv(name, '').strip()
    if re.fullmatch(r'[a-zA-Z0-9_=-]{1,256}', value):
        app.config[name] = value


@app.before_request
def prepare_public_page():
    if (request.method in ('GET', 'HEAD')
            and request.host in ('www.' + seo.DOMAIN, 'yiyufish.com', 'www.yiyufish.com')
            and request.endpoint not in ('static', 'google_verification', 'baidu_verification', 'api_articles')):
        path = request.full_path if request.query_string else request.path
        return redirect(seo.ORIGIN + path, code=301)
    g.lang = 'en' if request.path.startswith('/en/') else 'zh'
    g.prefix = '/en' if g.lang == 'en' else ''


app.jinja_env.filters['english_brand'] = english_brand
app.jinja_env.filters['markdown'] = lambda text: markdown.markdown(text, extensions=['extra', 'nl2br'])

# Database helper
DB_PATH = os.path.join(os.path.dirname(__file__), 'yiyu.db')

def get_db():
    db = getattr(g, '_database', None)
    if db is None:
        db = g._database = sqlite3.connect(DB_PATH)
        db.row_factory = sqlite3.Row
    return db

@app.teardown_appcontext
def close_connection(exception):
    db = getattr(g, '_database', None)
    if db is not None:
        db.close()

@app.after_request
def add_header(response):
    """
    Add headers to both force latest IE rendering engine or Chrome Frame,
    and also to cache the rendered page for 0 seconds.
    """
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    response.headers['Cache-Control'] = 'public, max-age=0'
    if request.path == '/api/lead':
        response.headers['Cache-Control'] = 'no-store'
    return response



@app.route('/tool_copywriting')
def tools_copywriting():
    return render_template('tools/copywriting.html')

@app.route('/tool_douyin_video')
def tools_douyin_video():
    return render_template('tools/douyin_video.html')

@app.route('/tools')
def tools():
    return render_template('tools.html')

@app.route('/google874ee59ae72b9946.html')
def google_verification():
    return send_from_directory(app.static_folder, 'google874ee59ae72b9946.html', mimetype='text/html')


@app.route('/baidu_verify_codeva-MS7CFWsBdM.html')
def baidu_verification():
    return send_from_directory(app.static_folder, 'baidu_verify_codeva-MS7CFWsBdM.html', mimetype='text/html')


@app.route('/favicon.ico')
def favicon():
    return send_from_directory(app.static_folder, 'favicon.ico', mimetype='image/x-icon')

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/yiyu')
def yiyu_landing():
    return render_template('yiyu.html')

@app.route('/api/lead', methods=['POST'])
def submit_lead():
    def result(payload, status=200):
        response = jsonify(payload)
        response.status_code = status
        response.headers['Cache-Control'] = 'no-store'
        return response

    if request.headers.get('Origin') not in (None, request.host_url.rstrip('/')):
        return result({'ok': False, 'message': '请从官网提交需求。'}, 403)
    if request.mimetype != 'application/x-www-form-urlencoded':
        return result({'ok': False, 'message': '提交格式不正确，请刷新页面后重试。'}, 415)
    if len(request.get_data()) > 32768:
        return result({'ok': False, 'message': '填写内容过长，请精简后重试。'}, 413)
    fields = {
        'entry.659206793': 100,
        'entry.649232157': 64,
        'entry.1259853372': 200,
        'entry.1105577049': 20,
        'entry.853679754': 2000,
    }
    data = {key: request.form.get(key, '').strip() for key in fields}
    city = request.form.get('company_city', '').strip()
    if len(city) > 100 or any(len(data[key]) > limit for key, limit in fields.items()):
        return result({'ok': False, 'message': '填写内容过长，请精简后重试。'}, 400)
    contact_type = request.form.get('contact_type', 'phone')
    contact = data['entry.649232157']
    if (not data['entry.659206793'] or contact_type not in ('phone', 'wechat', 'telegram')
            or len(contact) < (6 if contact_type == 'phone' else 1)
            or (contact_type == 'phone' and len(contact) > 32)
            or data['entry.1105577049'] not in ('了解产品', '预约演示', '获取报价', '合作咨询')
            or request.form.get('consent') != 'on'):
        return result({'ok': False, 'message': '请补全称呼、选择并填写一种联系方式，并勾选信息使用同意。'}, 400)
    if contact_type != 'phone':
        data['entry.649232157'] = ('微信号' if contact_type == 'wechat' else 'TG号') + '：' + contact
    data['entry.562954983'] = city
    data.update({'fvv': '1', 'pageHistory': '0', 'entry.1105577049_sentinel': ''})
    uncertain = {'ok': False, 'message': '暂未确认提交结果，请勿重复提交。'}
    try:
        upstream = requests.post(
            'https://docs.google.com/forms/d/e/1FAIpQLScjINC9CbqMsOR3sbCdIb-lFAT80P395F_kjyaL4M-QBjLTNw/formResponse?hl=en',
            data=data, headers={'Accept-Language': 'en-US,en;q=0.9'}, timeout=(2, 4),
        )
        confirmed = re.search(r'''<div\b[^>]*class=["'][^"']*\bvHW8K\b[^"']*["'][^>]*>\s*Your response has been recorded\.''', upstream.text, re.I)
        if upstream.status_code != 200 or not confirmed:
            return result(uncertain, 502)
        return result({'ok': True})
    except requests.Timeout:
        return result(uncertain, 504)
    except requests.RequestException:
        return result(uncertain, 502)

@app.route('/about')
def about():
    return render_template('company.html', page='about')

@app.route('/contact')
def contact():
    return render_template('company.html', page='contact')

@app.route('/privacy')
def privacy():
    return render_template('company.html', page='privacy')

@app.route('/terms')
def terms():
    return render_template('company.html', page='terms')

@app.route('/pricing')
def pricing():
    return render_template('pricing.html')

@app.route('/product-intro')
def product_intro():
    return render_template('product_intro.html')

@app.route('/dashboard')
def dashboard():
    return render_template('dashboard.html')

@app.route('/articles')
def articles():
    rows = get_db().execute('SELECT * FROM articles ORDER BY id DESC')
    articles_list = []
    for row in rows:
        if not seo.is_public(row):
            continue
        article = dict(row)
        article['translated'] = seo.has_translation(row)
        articles_list.append(article)
    return render_template('articles.html', articles=articles_list)


@app.route('/article/<int:article_id>')
def article_detail(article_id):
    article = get_db().execute('SELECT * FROM articles WHERE id = ?', (article_id,)).fetchone()
    if article is None:
        abort(404)
    public = seo.is_public(article)
    translated = public and seo.has_translation(article)
    if g.lang == 'en' and not translated:
        abort(404)
    return render_template('article_detail.html', article=dict(article), noindex=not public,
                           translated=translated, published=seo.publication_date(article['date']))


# Separate endpoints let Frozen-Flask build both languages without query parameters.
for endpoint in (*seo.BILINGUAL, 'article_detail'):
    rule = next(app.url_map.iter_rules(endpoint))
    app.add_url_rule('/en' + rule.rule, endpoint + '_en', app.view_functions[endpoint])


@app.route('/robots.txt')
def robots():
    body = f"User-agent: *\nAllow: /\n\nSitemap: {seo.ORIGIN}/sitemap.xml\n"
    return Response(body, mimetype='text/plain')


@app.route('/sitemap.xml')
def sitemap():
    rows = get_db().execute('SELECT * FROM articles ORDER BY id DESC')
    return Response(seo.sitemap(rows), mimetype='application/xml')


@app.route('/api/articles.json')
def api_articles():
    """提供给外部拉取 Agent 每日生成文章数据的只读接口"""
    from flask import jsonify
    db = get_db()
    cur = db.cursor()
    # 默认返回较完整的历史列表，避免静态导出后只剩最新几篇。
    limit = request.args.get('limit', default=50, type=int) or 50
    limit = max(1, min(limit, 200))
    cur.execute(
        'SELECT id, category_id, title, title_en, summary, summary_en, content, content_en, date, views, seo_keywords FROM articles ORDER BY id DESC LIMIT ?',
        (limit,)
    )
    db_articles = cur.fetchall()
    
    articles_list = [dict(row) for row in db_articles]
    
    return jsonify({
        "status": "success",
        "count": len(articles_list),
        "data": articles_list
    })

@app.route('/api/tools/douyin-video/parse', methods=['POST'])
def api_douyin_video_parse():
    payload = request.get_json(silent=True) or {}
    video_url = payload.get('url', '')

    try:
        data = parse_douyin_video(video_url)
    except DouyinParseError as exc:
        return jsonify({
            "success": False,
            "message": str(exc)
        }), 400
    except Exception as exc:
        return jsonify({
            "success": False,
            "message": f"解析失败：{exc}"
        }), 500

    return jsonify({
        "success": True,
        "data": data
    })

@app.route('/api/tools/douyin-video/download', methods=['POST'])
def api_douyin_video_download():
    payload = request.get_json(silent=True) or {}
    play_url = (payload.get('playUrl') or '').strip()
    title = payload.get('title') or 'douyin-video'

    if not play_url.startswith(('http://', 'https://')):
        return jsonify({
            "success": False,
            "message": "缺少可下载的视频地址。"
        }), 400

    safe_title = re.sub(r'[\\/:*?"<>|\r\n]+', '_', title).strip('_')[:80] or 'douyin-video'

    try:
        upstream = requests.get(
            play_url,
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/125.0.0.0 Safari/537.36"
                ),
                "Referer": "https://www.douyin.com/",
            },
            stream=True,
            timeout=30,
        )
        upstream.raise_for_status()
    except requests.RequestException as exc:
        return jsonify({
            "success": False,
            "message": f"下载视频失败：{exc}"
        }), 502

    def generate():
        for chunk in upstream.iter_content(chunk_size=1024 * 256):
            if chunk:
                yield chunk

    response = Response(generate(), mimetype=upstream.headers.get('content-type') or 'video/mp4')
    response.headers['Content-Disposition'] = f'attachment; filename="{safe_title}.mp4"'
    response.headers['Cache-Control'] = 'no-store'
    content_length = upstream.headers.get('content-length')
    if content_length:
        response.headers['Content-Length'] = content_length
    return response

def scheduled_job():
    print("Running scheduled daily article generation...")
    generate_daily_articles()
    
    print("Articles generated. Triggering static site build...")
    try:
        from build_dist import freezer
        freezer.app.config['FREEZER_DEFAULT_MIMETYPE'] = 'text/html'
        freezer.app.config['FREEZER_REMOVE_EXTRA_FILES'] = False
        print(f"Building static site to: {freezer.app.config['FREEZER_DESTINATION']}")
        freezer.freeze()
        print("Build complete! Static site updated.")
    except Exception as e:
        print(f"Error during static site build: {e}")

def run_scheduler():
    """Background thread to run scheduled tasks"""
    # Run the agent and then build the static site every day at 00:00 (Midnight)
    schedule.every().day.at("00:00").do(scheduled_job)
    
    # You can also run it every few minutes for testing if needed
    # schedule.every(10).minutes.do(scheduled_job)
    
    while True:
        schedule.run_pending()
        time.sleep(60)

if __name__ == '__main__':
    # Start the scheduler thread
    scheduler_thread = Thread(target=run_scheduler, daemon=True)
    scheduler_thread.start()
    
    print("Starting server...")
    try:
        app.run(debug=True, host='0.0.0.0', port=5001)
    except Exception as e:
        print(f"Error: {e}")
