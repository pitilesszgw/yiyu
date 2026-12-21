"""Editorial planning and pre-publication checks for the bilingual article feed."""

import re
import unicodedata

import seo

# Match specific intents, not broad platform names shared by almost every article.
TOPICS = {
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


def matches(topic, text):
    return re.search(TOPICS[topic][0], text, re.I) is not None


def plan_topics(history, count, performance=None):
    """History is newest first. Prefer neglected topics and avoid recent repeats."""
    def priority(topic):
        hits = [i for i, row in enumerate(history) if matches(topic, row['title'])]
        metrics = (performance or {}).get(topic, {})
        # Use a bounded boost only for topics with a substantial search sample.
        impressions = metrics.get('impressions', 0)
        boost = 0
        if impressions >= 1000:
            boost = 2 if 10 < metrics.get('position', 0) <= 20 else 1
        return (sum(i < 12 for i in hits), sum(i < 90 for i in hits) - boost, len(hits))

    return sorted(TOPICS, key=priority)[:count]


def normalized(text):
    text = re.sub(r'<[^>]+>', '', text or '')
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', text).casefold())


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
            self.bodies.append(normalized(row['content' + suffix]))

    def validate(self, row):
        if not seo.is_public(row) or not seo.has_translation(row):
            raise ValueError('正文含测试占位内容或英文翻译不完整')
        for suffix in ('', '_en'):
            title = normalized(row['title' + suffix])
            body = normalized(row['content' + suffix])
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
