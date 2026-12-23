import json
import os
import random
import re
import sys
import time
from datetime import datetime, timedelta, timezone

# Add the current directory to sys.path so we can import local helpers.
sys.path.append(os.path.dirname(__file__))
from db import get_db_connection
from editorial import (
    ArticleIndex, COMMERCIAL_TERMS, COMMERCIAL_TOPICS, TOPICS, TOPIC_GROUPS,
    article_topics, brand_angle, daily_candidates, normalized, related_page, validate_article_brand,
)
from seo import is_public
from brand import BRAND, BRAND_INTRO
from dogtoken import DogTokenClient, GenerationBlocked


DAILY_ARTICLE_COUNT = len(TOPIC_GROUPS)
VALID_CATEGORY_IDS = {"news", "insight", "guide", "update"}
BEIJING_TZ = timezone(timedelta(hours=8))

ARTICLE_FORMATS = [
    "运营清单：用可执行步骤和检查项组织，不要写成长篇论文",
    "案例拆解：用一个具体场景开头，拆出问题、判断、处理动作和结果",
    "问答短文：用 4-6 个真实业务问题展开，答案要直接、有判断",
    "故障排查：从异常现象出发，列出可能原因、排查顺序及确认结果的方法",
    "SOP 手册：按步骤写，适合运营同事照着执行",
    "观点评论：先给明确结论，再用少量事实和运营经验支撑",
]

# Rotate by prior coverage of this keyword, even across independent CI runs.
COMMERCIAL_FORMATS = [
    ("产品选型：从采购方需求列出筛选条件、演示问题和淘汰标准", "product-intro"),
    ("系统对比：用相同指标比较表格和专用系统的适用边界", "product-intro"),
    ("采购指南：列出试用、验收、签约前需要核实的事项", "pricing"),
    ("成本分析：拆分席位、迁移、培训和维护成本，提供估算公式", "pricing"),
    ("场景解决方案：围绕一个具体业务瓶颈，给出处理和验证步骤", "product-intro"),
    ("功能解析：围绕一个关键动作，列出输入、结果和异常分支", "product-intro"),
    ("采购问答：回答选购时关于方案、用量和预算的实际疑问", "pricing"),
    ("操作指南：用可复现的试用步骤组织一份验收清单", "product-intro"),
    ("业务痛点：追溯一个运营问题的成因，比较几种改进方案", "product-intro"),
]
RELATED_LINKS = {
    "product-intro": {
        "zh": f"[查看{BRAND['zh']}的多平台账户管理演示](/product-intro)",
        "en": f"[Explore the {BRAND['en']} ad account management demo](/en/product-intro)",
    },
    "pricing": {
        "zh": f"[对比{BRAND['zh']}的方案与定价](/pricing)",
        "en": f"[Compare {BRAND['en']} plans and pricing](/en/pricing)",
    },
    "tools": {
        "zh": f"[查看{BRAND['zh']}的广告文案和视频工具](/tools)",
        "en": f"[Explore {BRAND['en']} ad copy and video tools](/en/tools)",
    },
    "about": {
        "zh": f"[了解{BRAND['zh']}](/about)",
        "en": f"[About {BRAND['en']} (in Chinese)](/about)",
    },
}


def commercial_format(topic, history):
    coverage = sum(topic in article_topics(row) for row in history)
    offset = list(COMMERCIAL_TOPICS).index(topic)
    return COMMERCIAL_FORMATS[(coverage + offset) % len(COMMERCIAL_FORMATS)]


def prepare_commercial_article(article, topic):
    english = COMMERCIAL_TOPICS[topic][0]
    if any(normalized(topic) not in normalized(article[field]) for field in ("title", "summary", "content")):
        raise ValueError(f"中文标题、摘要和正文都需自然包含「{topic}」")
    if not any(normalized(english) in normalized(article[field]) for field in ("title_en", "summary_en")):
        raise ValueError(f"英文标题或摘要需包含「{english}」")

    terms = {}
    for term in re.split(r"[,，;；、\n]", article["seo_keywords"]):
        key = normalized(term)
        if key and key not in COMMERCIAL_TERMS[topic]:
            terms.setdefault(key, term.strip())
    if not 3 <= len(terms) <= 5:
        raise ValueError("请单独提供 3 至 5 个互不重复的长尾关键词")
    article["seo_keywords"] = ",".join([topic, english, *terms.values()])


class ArticleRejected(RuntimeError):
    """Only editorial failures can be retried with a different topic."""


def beijing_now():
    return datetime.now(BEIJING_TZ)


def editorial_context(history, topic):
    related = [r['title'] for r in history if topic in article_topics(r)]
    recent = list(dict.fromkeys(related[:6] + [r['title'] for r in history[:12]]))
    return (
        f"聚焦{topic}，主要读者是同时管理多个平台、客户和广告账户的运营负责人或财务。"
        "以下同主题和近期标题只用于避开重复，请选择不同的问题、处理流程和例子。\n"
        + json.dumps(recent, ensure_ascii=False)
    )


def generate_article(client, topic, history, index, attempts):
    """
    Generate one medium-length SEO article with a varied editorial structure.
    """
    seo_context = editorial_context(history, topic)
    if topic in COMMERCIAL_TOPICS:
        article_format, default_page = commercial_format(topic, history)
        seo_context += f"""
核心关键词「{topic}」须自然出现在中文标题、摘要和正文中。英文对应词
「{COMMERCIAL_TOPICS[topic][0]}」须用于英文标题或摘要，英文正文自然覆盖同一搜索意图。
seo_keywords 只填写 3 至 5 个相关中文长尾搜索词，不含上述两个核心词，由程序统一补入。
这是行业采购需求，不代表本站提供该系统或功能。以买方视角说明如何核验能力和限制，
不写厂商报价、接入承诺或未经证实的产品能力。"""
    else:
        article_format = random.choice(ARTICLE_FORMATS)
        default_page = "product-intro"
        seo_context += f"\n标题应明确体现「{topic}」这一行业主题。"
    system_prompt = f"""
你是“{BRAND['zh']}”的内容编辑、海外广告投放顾问和 SEO 优化师。
{BRAND['zh']}服务出海企业，核心场景包括海外广告账户开户、充值、余额预警、多账户管理、广告素材投放、财务对账与投放风控。

{seo_context}

本篇文章采用这种形式：{article_format}

品牌写法：
中文正文首次提及必须完整写作「{BRAND_INTRO}」，使用全角括号。如需再次提及，仅写「{BRAND['zh']}」。
英文正文只使用「{BRAND['en']}」。中英文正文各提及 1 至 2 次，放在对应的普通段落中。
{brand_angle(topic)} 结合「{TOPICS[topic][1]}」展开，避免固定套话和口号。
标题和摘要按语意决定是否提及品牌，不计入正文次数。不要把品牌名单独列出、写入小标题或代码。
不用旧品牌名或域名，不添加链接，文末推荐由程序处理。不得虚构客户、业绩、官方合作关系或产品功能。

写作要求：
1. 中文正文控制在 900-1400 字左右，英文正文为专业翻译，不要写成 2000 字以上的长文。
2. 每篇文章都要有不同的结构，不要固定写“背景-策略-总结”三段式。
3. 内容要具体，优先写投放、账户、充值、素材、对账、风控中的真实运营问题。
4. 可以使用清单、步骤、案例、问答、短评、SOP 等形式，让文章看起来有新意。
5. 只用明确标注为“示例”的虚构数据，不虚构客户、业绩、平台政策、产品更新或时效承诺。
6. 标题不要总是“深度解析”“完整指南”，要更像真实官网文章标题。
7. Markdown 正文至少包含 2 个二级标题，可以包含三级标题、引用或列表，但不要堆砌。
8. SEO 关键词自然出现即可，不要机械重复。给出读者可以复用的字段清单或核对步骤。
9. 围绕一个具体问题写作，说明如何判断结果以及异常时如何处理。中英文示例、金额、结论保持一致。
10. 不声称任何渠道已接入，不编造来源或链接。使用 guide 或 insight 分类。

必须只输出一个合法 JSON 对象，不要输出代码块、前言或解释。字段如下：
{{
  "title": "中文标题",
  "title_en": "英文标题",
  "summary": "中文摘要，80-120 字",
  "summary_en": "英文摘要",
  "category_id": "guide 或 insight",
  "content": "中文 Markdown 正文",
  "content_en": "英文 Markdown 正文",
  "seo_keywords": "3-5 个长尾关键词，用逗号分隔"
}}
"""

    user_prompt = (
        f"请围绕“{TOPICS[topic][1]}”生成一篇适合以渔官网发布的 SEO 文章。"
        f"文章形式必须体现：{article_format}。"
    )

    last_error = None
    for attempt in range(1, attempts + 1):
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        if attempt > 1:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"上一版未通过检查（{last_error}）。请调整切入点、标题与正文后重新输出："
                        "1. 只返回一个合法 JSON 对象；"
                        "2. 不要输出 ```json 代码块标记；"
                        "3. 不要有任何前言、解释或结尾说明；"
                        "4. 所有必填字段都要非空；"
                        "5. 正文不要超长，保持中等篇幅。"
                    ),
                }
            )

        response_text = client.text_chat(messages)
        try:
            article = _parse_article_response(response_text)
            index.validate(article)
            validate_article_brand(article, history)
            if topic in COMMERCIAL_TOPICS:
                prepare_commercial_article(article, topic)
            else:
                terms = re.split(r"[,，]", article["seo_keywords"])
                article["seo_keywords"] = ",".join(dict.fromkeys([topic, *(t.strip() for t in terms if t.strip())]))
            page = related_page(topic, article["title"], default_page)
            article["content"] += "\n\n" + RELATED_LINKS[page]["zh"]
            article["content_en"] += "\n\n" + RELATED_LINKS[page]["en"]
            return article
        except (ValueError, TypeError, AttributeError) as exc:
            last_error = exc

    raise ArticleRejected(f"文章解析或质量检查连续 {attempts} 次未通过：{last_error}") from last_error


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```json"):
        stripped = stripped[7:]
    elif stripped.startswith("```"):
        stripped = stripped[3:]
    if stripped.endswith("```"):
        stripped = stripped[:-3]
    return stripped.strip()


def _extract_json_object(text: str) -> str:
    stripped = _strip_code_fence(text)
    if not stripped:
        raise ValueError("模型返回了空内容")

    if stripped.startswith("{") and stripped.endswith("}"):
        return stripped

    match = re.search(r"\{[\s\S]*\}", stripped)
    if not match:
        raise ValueError("未在模型输出中找到 JSON 对象")
    return match.group(0)


def _normalize_article_data(article_data: dict) -> dict:
    required_fields = [
        "title",
        "title_en",
        "summary",
        "summary_en",
        "category_id",
        "content",
        "content_en",
        "seo_keywords",
    ]
    for field in required_fields:
        value = article_data.get(field)
        if isinstance(value, str):
            article_data[field] = value.strip()
        if field != "seo_keywords" and not isinstance(value, str):
            raise ValueError(f"字段 {field} 需要文本")
        if not article_data.get(field):
            raise ValueError(f"字段 {field} 为空")

    category_id = article_data["category_id"].strip().lower()
    if category_id not in VALID_CATEGORY_IDS:
        category_map = {
            "official": "news",
            "announcement": "news",
            "analysis": "insight",
            "insights": "insight",
            "tutorial": "guide",
            "howto": "guide",
            "product": "update",
        }
        category_id = category_map.get(category_id, "insight")
    article_data["category_id"] = category_id

    if isinstance(article_data["seo_keywords"], list):
        article_data["seo_keywords"] = ",".join(
            str(item).strip() for item in article_data["seo_keywords"] if str(item).strip()
        )

    if not isinstance(article_data["seo_keywords"], str) or not article_data["seo_keywords"]:
        raise ValueError("缺少有效的关键词")
    return article_data


def _parse_article_response(response_text: str) -> dict:
    json_text = _extract_json_object(response_text)
    article_data = json.loads(json_text)
    if not isinstance(article_data, dict):
        raise ValueError("模型返回的 JSON 不是对象")
    return _normalize_article_data(article_data)


def generate_daily_articles(performance=None, new_ids=None):
    """
    Generate a small daily batch to keep scheduled runs stable.
    """
    print(f"准备生成 {DAILY_ARTICLE_COUNT} 篇中英文文章")

    client = DogTokenClient()
    conn = get_db_connection()
    c = conn.cursor()
    history = []
    used_images = set()
    for row in c.execute("SELECT * FROM articles ORDER BY id DESC"):
        used_images.add(row["image"])
        if is_public(row):
            history.append(row)
    index = ArticleIndex(history)
    slots = daily_candidates(history, performance)

    success_count = 0
    for i, (topic, backup) in enumerate(slots):
        print(f"\n正在生成第 {i + 1}/{DAILY_ARTICLE_COUNT} 篇文章，选题「{topic}」")
        try:
            # Reserve the last of three editorial attempts for a same-group fallback.
            try:
                article_data = generate_article(client, topic, history, index, attempts=2)
            except ArticleRejected as exc:
                print(f"主题「{topic}」{exc}，改用备选「{backup}」")
                topic = backup
                article_data = generate_article(client, topic, history, index, attempts=1)

            seed = random.randint(100, 999_999_999)
            while (image_url := f"https://picsum.photos/seed/yiyu{seed}/800/500") in used_images:
                seed += 1
            date_str = beijing_now().strftime("%Y-%m-%d")
            views = 0

            c.execute(
                """
                INSERT INTO articles (
                    category_id, title, summary, content, date, views, image,
                    seo_keywords, title_en, summary_en, content_en
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    article_data["category_id"],
                    article_data["title"],
                    article_data["summary"],
                    article_data["content"],
                    date_str,
                    views,
                    image_url,
                    article_data.get("seo_keywords", ""),
                    article_data.get("title_en", ""),
                    article_data.get("summary_en", ""),
                    article_data.get("content_en", ""),
                ),
            )

            used_images.add(image_url)
            if new_ids is not None:
                new_ids.append(c.lastrowid)
            index.add(article_data)
            history.insert(0, article_data)
            success_count += 1
            print(f"已保存文章 {c.lastrowid}")
            time.sleep(2)
        except GenerationBlocked as exc:
            if not success_count:
                conn.close()
                raise
            print(f"::warning::{exc}，本批只保留已通过检查的文章")
            break
        except Exception as e:
            print(f"主题「{topic}」生成失败：{e}")

    conn.commit()
    conn.close()
    print(
        f"\n[{beijing_now().strftime('%Y-%m-%d %H:%M:%S')}] Batch generation complete. "
        f"Successfully published {success_count}/{DAILY_ARTICLE_COUNT} articles."
    )
    return success_count


if __name__ == "__main__":
    generate_daily_articles()
