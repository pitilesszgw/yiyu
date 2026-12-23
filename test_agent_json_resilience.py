import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import agent
import dogtoken
import search_tools
from editorial import (
    ArticleIndex, COMMERCIAL_TOPICS, TOPICS, TOPIC_GROUPS, article_topics, daily_candidates, plan_topics,
    validate_article_brand, without_recommendation,
)


def make_article_payload(**overrides):
    payload = {
        "title": "TikTok 出海广告投放策略详解",
        "title_en": "TikTok Overseas Advertising Strategy Guide",
        "summary": "围绕投放策略、素材测试和预算控制的精简摘要。",
        "summary_en": "A concise summary covering strategy, creative testing, and budget control.",
        "category_id": "news",
        "content": "## 中文正文\n\n> 引言\n\n这是一篇足够完整的中文正文。",
        "content_en": "## English Content\n\n> Intro\n\nThis is a sufficiently complete English article.",
        "seo_keywords": "tiktok ads,overseas marketing,performance creative",
    }
    payload.update(overrides)
    return payload


def commercial_payload(topic, **overrides):
    english = COMMERCIAL_TOPICS[topic][0]
    fields = dict(
        title=f"{topic}如何选型？", title_en=f"How to choose {english}",
        summary=f"试用{topic}前要核实的事项。",
        content=f"## 验收标准\n\n评估{topic}时，可请以渔数媒（EyuAgency）演示如何核对权限。",
        content_en=f"## Testing\n\nWhen evaluating {english}, ask EyuAgency how to verify access controls.",
        category_id="analysis", seo_keywords=["交接清单", "多账户权限验证", "预算管理流程"],
    )
    return make_article_payload(**{**fields, **overrides})


class FakeDogTokenClient:
    responses = []

    def __init__(self, *args, **kwargs):
        self._index = 0

    def text_chat(self, messages):
        if self._index >= len(self.responses):
            raise AssertionError("FakeDogTokenClient responses exhausted")
        response = self.responses[self._index]
        self._index += 1
        return response


class AgentJsonResilienceTests(unittest.TestCase):
    @patch.dict("os.environ", DOGTOKEN_API_KEY="unit-test", DOGTOKEN_MODEL="")
    @patch("dogtoken.time.sleep")
    @patch("dogtoken.requests.post")
    def test_gateway_retries_transient_failures_and_reads_chat_content(self, post, sleep):
        ok = Mock(status_code=200)
        ok.content = json.dumps({"choices": [{"message": {"content": [{"text": "正文"}]}}]}).encode()
        post.side_effect = [dogtoken.requests.Timeout(), Mock(status_code=429), ok]
        messages = [{"role": "user", "content": "测试"}]
        self.assertEqual(dogtoken.DogTokenClient().text_chat(messages), "正文")
        self.assertEqual(post.call_count, 3)
        self.assertEqual(sleep.call_count, 2)
        self.assertEqual(post.call_args.args[0], "https://api.dogtoken.ai/v1/chat/completions")
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        self.assertEqual(post.call_args.kwargs["json"], {
            "model": "deepseek-flash", "messages": messages, "stream": False,
        })

    @patch.dict("os.environ", DOGTOKEN_API_KEY="unit-test")
    @patch("dogtoken.requests.post")
    @patch("agent.get_db_connection")
    def test_billing_error_stops_the_entire_batch(self, connect, post):
        connect.return_value.cursor.return_value.execute.return_value = []
        post.return_value = Mock(status_code=402, text="private diagnostic")
        with self.assertRaisesRegex(dogtoken.GenerationBlocked, "HTTP 402") as error:
            agent.generate_daily_articles()
        self.assertNotIn("private diagnostic", str(error.exception))
        post.assert_called_once()
        connect.return_value.close.assert_called_once()

    @patch.dict("os.environ", DOGTOKEN_API_KEY="unit-test", DOGTOKEN_MODEL="custom-model")
    @patch("dogtoken.requests.post")
    def test_bad_auth_or_model_does_not_retry(self, post):
        for status in [401, 403, 404, 200]:
            with self.subTest(status=status):
                post.reset_mock()
                post.return_value = Mock(status_code=status)
                post.return_value.content = b'{"error": {"code": "invalid_api_key"}}'
                with self.assertRaises(dogtoken.GenerationBlocked):
                    dogtoken.DogTokenClient().text_chat([])
                post.assert_called_once()
                self.assertEqual(post.call_args.kwargs["json"]["model"], "custom-model")

    def test_utf8_article_survives_incorrect_transport_encoding(self):
        article = make_article_payload()
        text = json.dumps(article, ensure_ascii=False)
        payload = {"choices": [{"message": {"content": text}}]}
        response = Mock(encoding="ISO-8859-1", content=json.dumps(payload, ensure_ascii=False).encode())
        parsed = agent._parse_article_response(dogtoken.DogTokenClient._content(response))
        self.assertEqual(parsed["content"], article["content"])
        ArticleIndex([]).validate(parsed)

    def test_rejects_repeated_or_untranslated_articles(self):
        example = make_article_payload(content="核对平台与广告账户的实际充值记录。" * 40)
        index = ArticleIndex([example])
        fresh = make_article_payload(title="申请额度的流程", title_en="Limit changes",
                                     content_en="Review a limit change.")
        index.validate(fresh)
        for changes in [
            {"title": "TikTok，出海广告投放策略详解！"},
            {"content_en": example["content_en"]},
            {"content": example["content"] + "补充说明"},
            {"content": "自动生成测试正文"},
            {"content_en": fresh["content"]},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                index.validate(dict(fresh, **changes))

    def test_topic_priority_uses_coverage_and_optional_search_data(self):
        rows = [{"title": "Google 批量充值", "views": 900000}]
        self.assertNotIn("批量充值", plan_topics(rows, 3))
        metrics = {"团队交接": {"impressions": 1500, "position": 12}}
        self.assertEqual(plan_topics(rows, 1, metrics), ["团队交接"])

    def test_monthly_rotation_and_format_diversity(self):
        history, seen, previous = [], set(), set()
        formats = {}
        self.assertEqual([len(group) for group in TOPIC_GROUPS], [6, 8, 15])
        for day in range(30):
            slots = daily_candidates(history)
            self.assertEqual(len(slots), 3)
            today = set()
            for group, (topic, backup) in zip(TOPIC_GROUPS, slots):
                self.assertIn(topic, group)
                self.assertIn(backup, group)
                self.assertNotEqual(topic, backup)
                if topic in COMMERCIAL_TOPICS:
                    style, _ = agent.commercial_format(topic, history)
                    self.assertNotEqual(formats.get(topic), style)
                    formats[topic] = style
                today.add(topic)
                row = {"title": f"第{day}天如何对账", "seo_keywords": topic + ",其他关键词"}
                self.assertEqual(article_topics(row), (topic,))
                history.insert(0, row)
            self.assertTrue(today.isdisjoint(previous))
            previous = today
            seen.update(today)
        self.assertEqual(seen, set(TOPICS))
        self.assertEqual(article_topics({"title": "客户管理要点", "seo_keywords": None}), ("客户管理",))

    def test_bilingual_search_metrics_boost_within_group(self):
        session = Mock()
        response = session.post.return_value
        response.status_code = 200
        response.json.return_value = {"rows": [
            {"keys": [query], "impressions": 1100, "clicks": 12, "position": 15}
            for query in ("Google 广告账户管理系统怎么选", "Ad Account Balance Monitoring")
        ]}
        metrics = search_tools.topic_metrics(session)
        slots = daily_candidates([], metrics)
        self.assertEqual([s[0] for s in slots[:2]], ["Google广告账户管理系统", "广告账户余额监控系统"])
        rows = [{"title": "Google 广告账户管理系统怎么选"}]
        self.assertNotEqual(daily_candidates(rows, metrics)[0][0], slots[0][0])

    def test_commercial_keyword_checks(self):
        topic = "广告账户自动充值系统"
        for changes in [
            {"title": "核实预算"}, {"summary": "缺少关键词"}, {"content": "内容跑题"},
            {"title_en": "A buyer's guide"}, {"seo_keywords": "选型,选型,验收"},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                payload = agent._normalize_article_data(commercial_payload(topic, **changes))
                agent.prepare_commercial_article(payload, topic)

    def test_brand_requires_visible_bilingual_prose_before_recommendations(self):
        article = agent._normalize_article_data(commercial_payload("广告账户自动充值系统"))
        intro = "以渔数媒（EyuAgency）"
        zh, en = article["content"], article["content_en"]
        validate_article_brand(article, [])
        validate_article_brand(dict(article, content=zh + "\n\n再向以渔数媒确认审批范围。",
                                    content_en=en + "\n\nAsk EyuAgency about approval limits."), [])
        for changes in [
            {"content": "以渔数媒支持广告账户自动充值系统。"},
            {"title": intro, "content": "请先核对权限。"},
            {"content": f"## {intro}\n\n请先核对权限。"},
            {"content": f"请先核对权限。\n\n{intro}"},
            {"content": f"请先核对权限。\n\n[查看{intro}](/product-intro)"},
            {"content": f"请先核对权限。\n\n`{intro}`"},
            {"content": zh + "以渔数媒和以渔数媒。"},
            {"content": zh + intro + "再次说明。"},
            {"content_en": "Verify access controls.", "summary_en": "EyuAgency"},
            {"content_en": "[See pricing](/other)"},
            {"content_en": en + " EyuAgency and EyuAgency."},
            {"content_en": en.replace("EyuAgency", "eyuagency")},
            {"content_en": en.replace("EyuAgency", "MyEyuAgencyTool")},
            {"title_en": "A guide by eyuagency"},
            {"content_en": en + " See [pricing](/other)."},
            {"content_en": en + " See Yiyu Digital Media."},
            {"summary": "请参考 www.yiyufish.com"},
            {"seo_keywords": "对账,Yoyu Media"},
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                validate_article_brand(dict(article, **changes), [])

    def test_brand_paragraph_compared_with_recent_articles_in_both_languages(self):
        article = agent._normalize_article_data(commercial_payload("广告代理商ERP系统"))
        old = make_article_payload()
        for key in ("content", "content_en"):
            previous = dict(old, **{key: article[key] + "\n\n[产品](/product-intro)"})
            updated = dict(article, **{key: "## Checklist\n\n" + article[key].replace("。", "！")})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "品牌段落"):
                validate_article_brand(updated, [previous])
            validate_article_brand(updated, [old] * 12 + [previous])

    def test_industry_retries_missing_brand_then_appends_localized_links(self):
        for title, zh_path, en_path in [
            ("如何核对跨平台账户管理权限", "/product-intro", "/en/product-intro"),
            ("跨平台账户管理成本分析", "/pricing", "/en/pricing"),
            ("跨平台账户管理中的广告素材分组", "/tools", "/en/tools"),
            ("跨平台账户管理服务商的公司介绍", "/about", "/about"),
        ]:
            with self.subTest(title=title):
                client = Mock()
                good = make_article_payload(
                    title=title, content="以渔数媒（EyuAgency）建议按账户分组复核权限。",
                    content_en="EyuAgency recommends checking access by account group.",
                )
                client.text_chat.side_effect = [json.dumps(make_article_payload()), json.dumps(good)]
                article = agent.generate_article(client, "跨平台账户管理", [], ArticleIndex([]), attempts=2)
                self.assertEqual(client.text_chat.call_count, 2)
                self.assertIn("以渔数媒（EyuAgency）", client.text_chat.call_args.args[0][-1]["content"])
                for field, path in (("content", zh_path), ("content_en", en_path)):
                    self.assertTrue(article[field].endswith(f"]({path})"))
                    self.assertEqual(without_recommendation(article[field]), good[field])
                    self.assertEqual(article[field].count("]("), 1)

    def test_commercial_output_and_duplicate_body_across_different_links(self):
        for topic, (english, _) in COMMERCIAL_TOPICS.items():
            with self.subTest(topic=topic):
                client = Mock()
                client.text_chat.return_value = json.dumps(commercial_payload(topic))
                index = ArticleIndex([])
                article = agent.generate_article(client, topic, [], index, attempts=1)
                self.assertEqual(article["seo_keywords"].split(",")[:2], [topic, english])
                self.assertIn(english, client.text_chat.call_args.args[0][0]["content"])
                index.add(article)
                duplicate = commercial_payload(topic, title="其他标题", title_en="A new title")
                with self.assertRaisesRegex(ValueError, "正文为空或与已有文章重复"):
                    index.validate(duplicate)

    @patch("agent.get_db_connection")
    @patch("agent.DogTokenClient")
    def test_missing_brands_exhaust_retries_without_inserting_articles(self, client, connect):
        cursor = connect.return_value.cursor.return_value
        cursor.execute.return_value = []
        chat = client.return_value.text_chat
        chat.return_value = json.dumps(make_article_payload())
        ids = []
        self.assertEqual(agent.generate_daily_articles(new_ids=ids), 0)
        self.assertEqual(chat.call_count, 9)
        self.assertEqual(ids, [])
        self.assertFalse(any('INSERT' in call.args[0] for call in cursor.execute.call_args_list))

    @patch("agent.time.sleep")
    @patch("agent.get_db_connection")
    @patch("agent.DogTokenClient")
    def test_bounded_fallback_and_partial_success(self, client, connect, sleep):
        cursor = connect.return_value.cursor.return_value
        cursor.execute.return_value = []
        fallback = daily_candidates([])[0][1]
        chat = client.return_value.text_chat
        chat.side_effect = ["{}", "{}", json.dumps(commercial_payload(fallback))] + ["{}"] * 6
        self.assertEqual(agent.generate_daily_articles(), 1)
        self.assertEqual(chat.call_count, 9)
        self.assertIn(fallback, cursor.execute.call_args.args[1][1])
        connect.return_value.commit.assert_called_once()

    def test_a_parses_json_wrapped_in_explanation_and_code_fence(self):
        wrapped_response = (
            "下面是按要求生成的内容，请查收。\n"
            "```json\n"
            f"{json.dumps(make_article_payload(), ensure_ascii=False)}\n"
            "```\n"
            "以上就是结果。"
        )

        article_data = agent._parse_article_response(wrapped_response)

        self.assertEqual(article_data["title"], "TikTok 出海广告投放策略详解")
        self.assertEqual(article_data["category_id"], "news")
        self.assertIn("performance creative", article_data["seo_keywords"])

    def test_b_normalizes_alias_category_and_keyword_list(self):
        response = json.dumps(
            make_article_payload(
                category_id="analysis",
                seo_keywords=["global ads", "account safety", "roi optimization"],
            ),
            ensure_ascii=False,
        )

        article_data = agent._parse_article_response(response)

        self.assertEqual(article_data["category_id"], "insight")
        self.assertEqual(
            article_data["seo_keywords"],
            "global ads,account safety,roi optimization",
        )

    def test_c_retries_invalid_response_and_persists_daily_articles(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            db_path = Path(temp_dir) / "test_articles.db"
            conn = sqlite3.connect(db_path)
            conn.execute(
                """
                CREATE TABLE articles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    content TEXT NOT NULL,
                    date TEXT NOT NULL,
                    views INTEGER DEFAULT 0,
                    image TEXT NOT NULL,
                    seo_keywords TEXT DEFAULT '',
                    title_en TEXT NOT NULL,
                    summary_en TEXT NOT NULL,
                    content_en TEXT NOT NULL
                )
                """
            )
            conn.commit()
            conn.close()

            def open_test_db():
                test_conn = sqlite3.connect(db_path)
                test_conn.row_factory = sqlite3.Row
                return test_conn

            product = commercial_payload("海外广告账户管理系统")
            FakeDogTokenClient.responses = [
                "这不是 JSON",
                f"```json\n{json.dumps(product, ensure_ascii=False)}\n```",
                json.dumps(product),  # duplicate in this batch
                json.dumps(commercial_payload("广告代理商ERP系统")),
                json.dumps(
                    make_article_payload(
                        title="跨平台账户管理的素材测试框架",
                        title_en="Cross-Platform Creative Testing Framework",
                        content="以渔数媒（EyuAgency）建议为每组素材记录测试时段和消耗。",
                        content_en="EyuAgency recommends recording spend and dates per creative.",
                        category_id="guide",
                    ),
                    ensure_ascii=False,
                ),
            ]

            with patch.object(agent, "DogTokenClient", FakeDogTokenClient), patch.object(
                agent, "get_db_connection", side_effect=open_test_db
            ), patch.object(
                agent.random,
                "randint",
                return_value=101,  # Force collisions within the same batch.
            ), patch.object(agent.time, "sleep", return_value=None):
                new_ids = []
                success_count = agent.generate_daily_articles(new_ids=new_ids)

            self.assertEqual(success_count, 3)
            self.assertEqual(new_ids, [1, 2, 3])

            check_conn = sqlite3.connect(db_path)
            rows = check_conn.execute(
                "SELECT title, category_id, seo_keywords, views, content, content_en, image FROM articles ORDER BY id"
            ).fetchall()
            check_conn.close()

            self.assertEqual(len(rows), 3)
            self.assertEqual(len({row[6] for row in rows}), 3)
            self.assertEqual([row[3] for row in rows], [0, 0, 0])
            self.assertEqual(rows[0][0], product["title"])
            self.assertIn("](/product-intro)", rows[0][4])
            self.assertIn("](/en/product-intro)", rows[0][5])
            self.assertEqual(rows[1][1], "insight")
            self.assertEqual(rows[1][2], "广告代理商ERP系统,ERP for advertising agencies,交接清单,多账户权限验证,预算管理流程")
            self.assertIn("](/pricing)", rows[1][4])
            self.assertIn("](/en/pricing)", rows[1][5])
            self.assertEqual(rows[2][1], "guide")
            self.assertTrue(rows[2][2].startswith("跨平台账户管理,"))
            self.assertIn("](/tools)", rows[2][4])
            self.assertIn("](/en/tools)", rows[2][5])
            for row in rows:
                self.assertIn("以渔数媒（EyuAgency）", without_recommendation(row[4]))
                self.assertIn("EyuAgency", without_recommendation(row[5]))


if __name__ == "__main__":
    unittest.main()
