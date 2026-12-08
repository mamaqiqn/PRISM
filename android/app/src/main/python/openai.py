# -*- coding: utf-8 -*-
"""安卓端 OpenAI 兼容客户端（纯 HTTP 实现）。

Chaquopy 无法安装官方 openai SDK（依赖二进制 pydantic-core），这里用 requests
实现 answer.py 用到的最小接口：
    client = OpenAI(base_url=..., api_key=...)
    client.chat.completions.create(model=..., messages=[...], extra_body={...}, max_tokens=...)
返回对象提供 .choices[0].message.content / .reasoning_content。
"""
import json

import requests


class _Message(object):
    def __init__(self, content="", reasoning_content=None):
        self.content = content
        self.reasoning_content = reasoning_content


class _Choice(object):
    def __init__(self, message):
        self.message = message


class _Completion(object):
    def __init__(self, choices, usage=None):
        self.choices = choices
        self.usage = usage or {}


class _Completions(object):
    def __init__(self, client):
        self._client = client

    def create(self, **kwargs):
        return self._client._create(**kwargs)


class _Chat(object):
    def __init__(self, client):
        self.completions = _Completions(client)


class OpenAI(object):
    def __init__(self, base_url="https://api.openai.com/v1", api_key="", http_client=None, **_kwargs):
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key or ""
        self.http_client = http_client
        self.chat = _Chat(self)

    def _create(self, **kwargs):
        body = {}
        extra = kwargs.pop("extra_body", None)
        if isinstance(extra, dict):
            body.update(extra)
        body.update(kwargs)
        body.setdefault("stream", False)
        url = self.base_url + "/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": "Bearer " + self.api_key,
        }
        resp = requests.post(url, headers=headers, data=json.dumps(body).encode("utf-8"),
                             timeout=90)
        if resp.status_code >= 400:
            text = (resp.text or "")[:300]
            raise RuntimeError("大模型接口返回 %s: %s" % (resp.status_code, text))
        try:
            data = resp.json()
        except Exception:
            raise RuntimeError("大模型接口返回非 JSON 内容")
        choices = []
        for item in (data.get("choices") or []):
            msg = item.get("message") or {}
            choices.append(_Choice(_Message(msg.get("content") or "",
                                            msg.get("reasoning_content"))))
        if not choices:
            raise RuntimeError("大模型接口未返回 choices")
        return _Completion(choices, data.get("usage"))
