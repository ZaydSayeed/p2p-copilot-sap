"""Test doubles."""

import hashlib
import json
import math
import re

from app.llm import LLMResponse


class FakeLLM:
    """Embeddings: hashed bag of words (keyword overlap = similarity). Chat: replies are
    popped from a script, so each test controls exactly what the "model" says."""

    model = "fake-granite"
    embedding_model = "fake-embed"

    def __init__(self, replies=()):
        self.replies = list(replies)
        self.prompts = []

    def embed(self, texts):
        out = []
        for t in texts:
            v = [0.0] * 768
            for w in re.findall(r"[a-z]{4,}", t.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 768] += 1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out

    def chat(self, system, user, json_schema=None):
        self.prompts.append(user)
        reply = self.replies.pop(0)
        return LLMResponse(
            reply if isinstance(reply, str) else json.dumps(reply), self.model, 5, 100, 40
        )
