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
from editorial import ArticleIndex, TOPICS, matches, plan_topics
from seo import is_public
from brand import BRAND
from dogtoken import DogTokenClient, GenerationBlocked


DAILY_ARTICLE_COUNT = 3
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


def beijing_now():
    return datetime.now(BEIJING_TZ)


def editorial_context(history, topic):
    related = [r['title'] for r in history if matches(topic, r['title'])]
    recent = list(dict.fromkeys(related[:6] + [r['title'] for r in history[:12]]))
    return (
        f"聚焦{topic}，主要读者是同时管理多个平台、客户和广告账户的运营负责人或财务。"
        "以下同主题和近期标题只用于避开重复，请选择不同的问题、处理流程和例子。\n"
        + json.dumps(recent, ensure_ascii=False)
    )


def generate_article(client, topic, seo_context, article_format, index=None):
    """
    Generate one medium-length SEO article with a varied editorial structure.
    """
    system_prompt = f"""
你是“{BRAND['zh']}”的内容编辑、海外广告投放顾问和 SEO 优化师。
{BRAND['zh']}服务出海企业，核心场景包括海外广告账户开户、充值、余额预警、多账户管理、广告素材投放、财务对账与投放风控。
英文标题、摘要和正文中提及“{BRAND['zh']}”或“以渔”时，品牌名统一写作“{BRAND['en']}”。

{seo_context}

本篇文章采用这种形式：{article_format}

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
        f"请以“{topic}”为主题或灵感，生成一篇适合以渔官网发布的 SEO 文章。"
        f"文章形式必须体现：{article_format}。"
    )

    last_error = None
    for attempt in range(1, 4):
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
            if index is not None:
                index.validate(article)
            return article
        except (ValueError, TypeError, AttributeError) as exc:
            last_error = exc

    raise RuntimeError(f"文章解析或质量检查连续 3 次未通过：{last_error}") from last_error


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
    history = [r for r in c.execute("SELECT * FROM articles ORDER BY id DESC") if is_public(r)]
    index = ArticleIndex(history)
    daily_topics = plan_topics(history, DAILY_ARTICLE_COUNT, performance)
    daily_formats = random.sample(ARTICLE_FORMATS, DAILY_ARTICLE_COUNT)

    success_count = 0
    for i, (topic, article_format) in enumerate(zip(daily_topics, daily_formats)):
        print(f"\n正在生成第 {i + 1}/{DAILY_ARTICLE_COUNT} 篇文章，选题「{topic}」")
        try:
            article_data = generate_article(
                client, TOPICS[topic][1], editorial_context(history, topic), article_format, index
            )

            seed = random.randint(100, 9999)
            image_url = f"https://picsum.photos/seed/yiyu{seed}/800/500"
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
