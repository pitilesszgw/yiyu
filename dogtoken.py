"""OpenAI-compatible text generation for the daily article job."""

import json
import os
import time

import requests


CHAT_URL = "https://api.dogtoken.ai/v1/chat/completions"
DEFAULT_MODEL = "deepseek-flash"
MAX_ATTEMPTS = 3


class GenerationBlocked(RuntimeError):
    """An error that a different article prompt cannot resolve."""


class DogTokenClient:
    def __init__(self):
        self.api_key = os.getenv("DOGTOKEN_API_KEY", "").strip()
        self.model = os.getenv("DOGTOKEN_MODEL", "").strip() or DEFAULT_MODEL
        if not self.api_key or not self.api_key.isascii() or any(c.isspace() for c in self.api_key):
            raise GenerationBlocked("请检查 DOGTOKEN_API_KEY 配置")

    def text_chat(self, messages):
        payload = {"model": self.model, "messages": messages, "stream": False}
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = requests.post(
                    CHAT_URL,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json=payload,
                    timeout=(10, 240),
                    allow_redirects=False,
                )
            except (requests.Timeout, requests.ConnectionError):
                reason = "连接失败或超时"
            else:
                status = response.status_code
                if status == 200:
                    return self._content(response)
                if status not in (408, 429) and not 500 <= status < 600:
                    hint = {
                        401: "请核对 DOGTOKEN_API_KEY",
                        402: "请检查账户余额与套餐额度",
                        403: "请检查密钥和模型权限",
                        404: "请检查模型名称和接口地址",
                    }.get(status, "请检查请求参数及模型配置")
                    raise GenerationBlocked(f"DogToken HTTP {status}，{hint}")
                reason = f"HTTP {status}"
            if attempt < MAX_ATTEMPTS:
                time.sleep(2 ** attempt)
        raise RuntimeError(f"DogToken 连续 {MAX_ATTEMPTS} 次请求失败，{reason}")

    @staticmethod
    def _content(response):
        # Provider error bodies can contain request details. Log only known codes.
        try:
            # Some gateways label UTF-8 JSON as text/plain. requests then
            # defaults to Latin-1 and silently corrupts non-ASCII strings.
            data = json.loads(response.content)
        except ValueError:
            raise RuntimeError("DogToken 未返回有效的 JSON 响应") from None
        if not isinstance(data, dict):
            raise RuntimeError("DogToken 响应格式异常")
        error = data.get("error")
        if isinstance(error, dict):
            code = str(error.get("code") or error.get("type"))
            if code in {"401", "402", "403", "invalid_api_key", "insufficient_quota",
                        "insufficient_balance", "model_not_found"}:
                raise GenerationBlocked(f"DogToken 错误 {code}，请检查密钥、套餐和模型权限")
            raise RuntimeError("DogToken 返回服务错误")
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError):
            raise RuntimeError("DogToken 响应缺少正文") from None
        if isinstance(content, list):
            content = "".join(
                part["text"] for part in content
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            )
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("DogToken 返回的正文为空")
        return content.strip()
