import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import agent
import dogtoken
from editorial import ArticleIndex, plan_topics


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

            FakeDogTokenClient.responses = [
                "这不是 JSON",
                f"```json\n{json.dumps(make_article_payload(), ensure_ascii=False)}\n```",
                json.dumps(make_article_payload(), ensure_ascii=False),  # duplicate in this batch
                json.dumps(
                    make_article_payload(
                        title="Google Ads 账户风控实战",
                        title_en="Google Ads Account Risk Control",
                        content="账户需要由运营同事逐一核对权限。",
                        content_en="Check the permissions on each account.",
                        category_id="analysis",
                        seo_keywords=["google ads", "account safety", "appeal process"],
                    ),
                    ensure_ascii=False,
                ),
                json.dumps(
                    make_article_payload(
                        title="Meta 广告素材测试框架",
                        title_en="Meta Creative Testing Framework",
                        content="为每组素材记录测试时段和消耗。",
                        content_en="Record spend and dates per creative.",
                        category_id="guide",
                    ),
                    ensure_ascii=False,
                ),
            ]

            with patch.object(agent, "DogTokenClient", FakeDogTokenClient), patch.object(
                agent, "get_db_connection", side_effect=open_test_db
            ), patch.object(
                agent.random,
                "sample",
                return_value=["topic-a", "topic-b", "topic-c"],
            ), patch.object(
                agent.random,
                "randint",
                side_effect=[101, 202, 303],
            ), patch.object(agent.time, "sleep", return_value=None):
                new_ids = []
                success_count = agent.generate_daily_articles(new_ids=new_ids)

            self.assertEqual(success_count, 3)
            self.assertEqual(new_ids, [1, 2, 3])

            check_conn = sqlite3.connect(db_path)
            rows = check_conn.execute(
                "SELECT title, category_id, seo_keywords, views FROM articles ORDER BY id"
            ).fetchall()
            check_conn.close()

            self.assertEqual(len(rows), 3)
            self.assertEqual([row[3] for row in rows], [0, 0, 0])
            self.assertEqual(rows[0][0], "TikTok 出海广告投放策略详解")
            self.assertEqual(rows[1][1], "insight")
            self.assertEqual(rows[1][2], "google ads,account safety,appeal process")
            self.assertEqual(rows[2][1], "guide")


if __name__ == "__main__":
    unittest.main()
