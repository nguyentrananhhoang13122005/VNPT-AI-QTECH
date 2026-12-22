"""Fixed competition gateway and model names. No discovery or external fallback."""

import re

import httpx
from openai import AsyncOpenAI

BASE_URL = "https://api.genai.vnpt.vn/llm/v1"
ALLOWED = frozenset(
    "vnptai-hackathon-2026/" + name for name in ("v-flash", "v-swift", "v-pro")
)


def check_gateway(url, models):
    if not url or url.rstrip("/") != BASE_URL:
        raise ValueError("Gateway không khớp tài liệu BTC")
    if (
        not models
        or not set(models).issubset(ALLOWED)
        or len(set(models)) != len(models)
    ):
        raise ValueError("Danh sách model sai hoặc trùng")


def client_for(url, models, key, timeout=60):
    check_gateway(url, models)
    if not key:
        raise ValueError("Thiếu key của đội")
    return AsyncOpenAI(
        base_url=url,
        api_key=key,
        timeout=timeout,
        max_retries=0,
        http_client=httpx.AsyncClient(
            follow_redirects=False, trust_env=False, timeout=timeout
        ),
    )


def redact(text, key):
    if key:
        text = text.replace(key, "[redacted]")
    return re.sub(
        r"(?i)\b(Bearer\s+|session=|VNPTAI_API_KEY=)[\w./+=%-]{6,}",
        r"\1[redacted]",
        text,
    )
