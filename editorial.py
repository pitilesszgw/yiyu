"""Editorial planning and pre-publication checks for the bilingual article feed."""

import re
import unicodedata
from difflib import SequenceMatcher
from functools import lru_cache
from html import unescape

import markdown

import seo
from brand import BRAND, BRAND_INTRO, BRAND_MENTION, ENGLISH_BRAND_NAME, LEGACY_BRAND

# Match specific intents, not broad platform names shared by almost every article.
INDUSTRY_TOPICS = {
    '跨平台账户管理': ('多平台|跨平台|cross.platform|multi.platform', 'Google、Meta、TikTok 账户怎样统一编号、分组和核对消耗'),
    '批量充值': ('批量充值|批量充款|bulk top.up|batch top.up', '一批充值部分到账时，怎样逐笔核对账户与工单'),
    '账户调额': ('调额|额度调整|额度变更|limit change|adjust.*limit', '调整账户额度时如何区分账户余额、卡片额度和申请金额'),
    '团队交接': ('交接|权限|handover|permissions', '成员交接时如何清点广告账户权限、客户归属和未完工单'),
    'Telegram 协作': ('telegram', '如何把 Telegram 群内的充值申请与后台结果逐笔核对'),
    '虚拟卡': ('虚拟卡|绑卡|换卡|virtual card', '广告账户换卡后怎样跟踪原卡和新卡的扣款流水'),
    '工单管理': ('工单|work order|ticket tracking', '代理团队如何定位开户、充值或调额工单卡在哪一步'),
    '多币种对账': ('多币种|汇差|multi.currency', '跨币种投放月结时如何拆分汇差、手续费和退款'),
    '账户开户': ('批量开户|账户开户|account opening', '批量开户前如何核对客户信息和账户交付清单'),
    '资金流水': ('资金流水|充值流水|transaction history', '充值后余额变化与实际入账金额不一致时，如何检查资金流水'),
    '账户异常': ('异常账户|账户异常|账户停用|disabled account', '账户停用后如何复核关联卡片、余额及未结事项'),
    '客户管理': ('客户隔离|客户分组|客户权限|client access', '代理团队如何按客户划分账户可见范围和审批职责'),
    '消耗分析': ('消耗分析|消耗排行|消耗报表|spend report', '多渠道消耗报表如何统一时区、统计范围和数据截止时间'),
    '余额预警': ('余额预警|low balance', '如何按近期消耗和充值周期设置不同账户的余额预警'),
    '财务对账': ('对账|reconcil', '如何将广告消耗、客户付款和发票逐项匹配'),
}

# Search intent and an English equivalent, not claims about product capabilities.
PRODUCT_TOPICS = {
    '海外广告账户管理系统': ('global ad account management software', '出海团队如何验收多平台账户的集中管理能力'),
    'Facebook广告账户管理系统': ('Facebook ad account management software', '代理团队如何核对不同客户的资产归属和授权范围'),
    'Google广告账户管理系统': ('Google Ads account management software', '投放负责人如何跨账户核对预算、消耗和结算周期'),
    'TikTok广告账户管理系统': ('TikTok ad account management software', '短视频投放团队如何按市场分配账户并跟踪预算'),
    '出海广告代理商管理系统': ('global ad agency management software', '代理商如何串联客户开户、交付、对账和权限交接'),
    '海外广告账户管理SaaS': ('SaaS for global ad account management', '企业如何评估席位、数据迁移成本与退出方案'),
}
SOLUTION_TOPICS = {
    '广告代理商ERP系统': ('ERP for advertising agencies', '代理商如何划分业务系统与财务软件的职责和数据边界'),
    '广告账户批量充值系统': ('bulk ad account funding', '运营团队如何核验批量充值中的部分失败与重复申请'),
    '海外广告资金管理系统': ('global ad spend management', '财务如何追踪跨币种资金从付款到实际消耗的差异'),
    '广告账户自动充值系统': ('automatic ad account top-ups', '投放团队评估自动充值前要验证哪些限额、审批与停用条件'),
    '广告代理商财务对账系统': ('ad agency reconciliation software', '代理商财务如何按客户匹配消耗、发票与退款'),
    '多渠道广告数据管理平台': ('cross-channel ad reporting', '投放管理人员如何验证时区、归因窗口与汇总口径'),
    '广告账户余额监控系统': ('ad account balance monitoring', '运营团队如何评估预警阈值与异常升级流程'),
    '海外广告虚拟卡管理平台': ('virtual cards for global advertising', '资金管理人员如何核验换卡、扣款、退款和交易归属'),
}
COMMERCIAL_TOPICS = {**PRODUCT_TOPICS, **SOLUTION_TOPICS}
TOPICS = {**COMMERCIAL_TOPICS, **INDUSTRY_TOPICS}
TOPIC_GROUPS = (PRODUCT_TOPICS, SOLUTION_TOPICS, INDUSTRY_TOPICS)


def normalized(text):
    text = re.sub(r'<[^>]+>', '', text or '')
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', text).casefold())


COMMERCIAL_TERMS = {
    name: (normalized(name), normalized(english))
    for name, (english, _) in COMMERCIAL_TOPICS.items()
}


def matching_topics(text):
    value = normalized(text)
    for topic, terms in COMMERCIAL_TERMS.items():
        if any(term in value for term in terms):
            yield topic
    for topic, (pattern, _) in INDUSTRY_TOPICS.items():
        if topic in text or re.search(pattern, text, re.I):
            yield topic


@lru_cache(maxsize=4096)
def _title_topics(title):
    return tuple(matching_topics(title))


def article_topics(row):
    # New rows put the chosen topic first. Older archives may only have a title.
    keywords = row['seo_keywords'] if 'seo_keywords' in row.keys() else ''
    first = re.split('[,，]', keywords or '', maxsplit=1)[0].strip()
    if first in TOPICS:
        return (first,)
    return _title_topics(row['title'])


def plan_topics(history, count, performance=None, topics=INDUSTRY_TOPICS):
    """History is newest first. Prefer neglected topics and avoid recent repeats."""
    coverage = {topic: [] for topic in topics}
    for i, row in enumerate(history):
        for topic in article_topics(row):
            if topic in coverage:
                coverage[topic].append(i)

    def priority(topic):
        hits = coverage[topic]
        metrics = (performance or {}).get(topic, {})
        # Use a bounded boost only for topics with a substantial search sample.
        impressions = metrics.get('impressions', 0)
        boost = 0
        if impressions >= 1000:
            boost = 2 if 10 < metrics.get('position', 0) <= 20 else 1
        return (sum(i < 12 for i in hits), sum(i < 90 for i in hits) - boost,
                len(hits), -hits[0] if hits else -len(history))

    return sorted(topics, key=priority)[:count]


def daily_candidates(history, performance=None):
    """One primary and one fallback per slot, ordered P0, P1, industry."""
    return [plan_topics(history, 2, performance, group) for group in TOPIC_GROUPS]


def brand_angle(topic):
    if topic in PRODUCT_TOPICS:
        return '从采购方视角，结合一个账户管理场景，写明产品演示时应向对方核实的细节。'
    if topic in SOLUTION_TOPICS:
        return '从业务痛点出发，说明试用时可请品牌方协助验证的一个异常分支和验收依据。'
    return '在操作步骤中以品牌编辑的身份给出一项具体建议，说明适用条件和如何复核。'


def related_page(topic, title, default):
    subject = f'{topic} {title}'
    if re.search(r'公司介绍|品牌介绍|关于我们', subject):
        return 'about'
    if re.search(r'采购|定价|报价|价格|成本分析|使用成本|订阅费|迁移成本', subject):
        return 'pricing'
    if re.search(r'素材|文案|视频解析|运营工具', subject):
        return 'tools'
    return default


def without_recommendation(text):
    # A generated recommendation must not make a duplicate body look new.
    return re.sub(r'\n\n\[[^\n]*\]\(/(?:en/)?(?:pricing|product-intro|tools|about)\)\s*$', '', text or '')


def normalized_body(text):
    return normalized(without_recommendation(text))


@lru_cache(maxsize=64)
def _brand_paragraphs(text):
    # Inspect visible paragraphs, excluding headings, code, and generated links.
    body = without_recommendation(text)
    if not BRAND_MENTION.search(body):
        return ()
    rendered = markdown.markdown(body, extensions=['extra', 'nl2br'])
    rendered = re.sub(r'<!--.*?-->|<code\b[^>]*>.*?</code>', '', rendered, flags=re.S)
    paragraphs = (unescape(re.sub(r'<[^>]+>', '', p)) for p in re.findall(r'<p>(.*?)</p>', rendered, re.S))
    return tuple(p for p in paragraphs if BRAND_MENTION.search(p))


def validate_article_brand(article, history):
    """Validate new model output before appending either localized recommendation."""
    if LEGACY_BRAND.search(article['seo_keywords']):
        raise ValueError('请从关键词中移除旧品牌名和旧域名')
    for lang, suffix in (('zh', ''), ('en', '_en')):
        body = article['content' + suffix]
        text = '\n'.join(article[field + suffix] for field in ('title', 'summary', 'content'))
        if LEGACY_BRAND.search(text):
            raise ValueError('请移除旧品牌名和旧域名')
        if seo.DOMAIN in text.lower() or re.search(r'https?://|\]\s*[\[(]|<a\b|^\s*\[.+?\]:', text, re.I | re.M):
            raise ValueError('请勿自行添加链接，文末链接由程序生成')
        if lang == 'en' and BRAND_MENTION.findall(text) != ENGLISH_BRAND_NAME.findall(text):
            raise ValueError(f'英文品牌名请统一写作 {BRAND["en"]}')

        first = BRAND_INTRO if lang == 'zh' else BRAND['en']
        mentions = BRAND_MENTION.findall(body)
        paragraphs = _brand_paragraphs(body)
        if (mentions not in ([first], [first, BRAND[lang]])
                or BRAND_MENTION.findall('\n'.join(paragraphs)) != mentions):
            raise ValueError(f'请在正文段落中首次使用「{first}」，可再提一次「{BRAND[lang]}」')

        recent = [normalized(BRAND_MENTION.sub('', p)) for row in history[:12]
                  for p in _brand_paragraphs(row['content' + suffix])]
        for paragraph in paragraphs:
            context = normalized(BRAND_MENTION.sub('', paragraph))
            if not context:
                raise ValueError('请将品牌名写进具体的业务建议中')
            if any(SequenceMatcher(None, context, old, autojunk=False).ratio() >= .9 for old in recent):
                raise ValueError('品牌段落与近期文章重复，请换一个具体场景和核对步骤')
            recent.append(context)


class ArticleIndex:
    """Compare both languages, including articles accepted earlier in this batch."""
    def __init__(self, history):
        self.titles = set()
        self.bodies = []
        for row in history:
            self.add(row)

    def add(self, row):
        for suffix in ('', '_en'):
            self.titles.add(normalized(row['title' + suffix]))
            self.bodies.append(normalized_body(row['content' + suffix]))

    def validate(self, row):
        if not seo.is_public(row) or not seo.has_translation(row):
            raise ValueError('正文含测试占位内容或英文翻译不完整')
        for suffix in ('', '_en'):
            title = normalized(row['title' + suffix])
            body = normalized_body(row['content' + suffix])
            if not title or title in self.titles:
                raise ValueError('标题为空或与已有文章重复')
            if not body or body in self.bodies:
                raise ValueError('正文为空或与已有文章重复')
            if not suffix and not re.search(r'[\u4e00-\u9fff]', body):
                raise ValueError('缺少中文正文')
            if suffix and (not re.search(r'[a-z]', body) or not re.search(r'[a-z]', title)
                           or title == normalized(row['title'])):
                raise ValueError('请提供独立的英文标题和正文')
            # Reject cosmetic rewrites using overlapping 12-character sequences.
            if len(body) >= 200:
                grams = {body[i:i+12] for i in range(len(body) - 11)}
                for old in self.bodies:
                    if not .8 * len(body) <= len(old) <= 1.25 * len(body):
                        continue
                    overlap = sum(old[i:i+12] in grams for i in range(len(old) - 11))
                    if overlap >= .85 * (len(old) - 11):
                        raise ValueError('正文与历史文章高度相似')
