"""Public URLs shared by Flask and the static site build."""

from datetime import date
import re
from xml.etree import ElementTree as ET

from flask import url_for

DOMAIN = 'eyuagency.com'
ORIGIN = 'https://' + DOMAIN
BILINGUAL = ('index', 'product_intro', 'articles', 'tools', 'pricing')
CHINESE_ONLY = ('tools_copywriting', 'tools_douyin_video', 'about', 'contact', 'privacy', 'terms')

# Older seed articles have no publication flag. Keep their original URLs accessible.
PLACEHOLDERS = ('自动生成测试正文', 'this is the english mock content', 'after setting up the api key, this will be replaced')


def is_public(article):
    if not (article['title'] or '').strip() or not (article['content'] or '').strip():
        return False
    for key in ('summary', 'content', 'summary_en', 'content_en'):
        text = (article[key] or '').lower()
        if any(marker in text for marker in PLACEHOLDERS):
            return False
    return True


def has_translation(article):
    # Some legacy records repeat the Chinese body or only translate the headings.
    body = (article['content_en'] or '').strip()
    return bool((article['title_en'] or '').strip() and body
                and body != (article['content'] or '').strip()
                and len(re.findall(r'[\u4e00-\u9fff]', body)) < len(body) * .15)


def publication_date(value):
    try:
        return date.fromisoformat((value or '')[:10]).isoformat()
    except ValueError:
        return None


def sitemap(articles):
    root = ET.Element('urlset', xmlns='http://www.sitemaps.org/schemas/sitemap/0.9')

    def add(endpoint, **params):
        item = ET.SubElement(root, 'url')
        ET.SubElement(item, 'loc').text = ORIGIN + url_for(endpoint, **params)

    for endpoint in BILINGUAL:
        add(endpoint)
        add(endpoint + '_en')
    for endpoint in CHINESE_ONLY:
        add(endpoint)
    for article in articles:
        if is_public(article):
            add('article_detail', article_id=article['id'])
            if has_translation(article):
                add('article_detail_en', article_id=article['id'])
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)
