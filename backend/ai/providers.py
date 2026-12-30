"""External LLM/Vision REST adapters (Gemini / OpenAI) with retries and strict validation (Agent 10)."""
from __future__ import annotations

import base64
import json
import time
import urllib.error
import urllib.request
from typing import Any, Callable

from .local_engine import CATEGORIES, CATEGORY_DEPT_CODE, CATEGORY_LABELS

_RETRYABLE_HTTP_CODES = {408, 429, 500, 502, 503, 504}

_SYSTEM_PROMPT = (
    "You are CivicPulse municipal triage AI. Analyze the infrastructure report and return ONLY valid JSON "
    "with keys: suggested_category (one of "
    + ", ".join(CATEGORIES)
    + "), suggested_severity (low|medium|high|critical), urgency_score (0-100 integer), "
    "confidence (0.0-1.0 float), explanation (array of 2-4 concise evidence strings)."
)


class AIProviderError(RuntimeError):
    """Raised when an external AI provider fails or returns an invalid payload."""


def _parse_json_block(text: str) -> dict[str, Any]:
    cleaned = (text or "").strip()
    if not cleaned:
        raise AIProviderError("Empty response text from AI provider.")
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise AIProviderError("AI provider response JSON must be an object.")
    return parsed


def validate_and_normalize_response(raw: dict[str, Any], provider: str, *, used_image: bool = False) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise AIProviderError("AI response must be a JSON object.")
    if "suggested_category" not in raw or "suggested_severity" not in raw:
        raise AIProviderError("AI response missing required keys (suggested_category, suggested_severity).")
    cat = str(raw.get("suggested_category", "")).strip().lower()
    if cat not in CATEGORIES:
        raise AIProviderError(f"AI returned unknown category '{cat}'.")
    sev = str(raw.get("suggested_severity", "")).strip().lower()
    if sev not in ("low", "medium", "high", "critical"):
        raise AIProviderError(f"AI returned unknown severity '{sev}'.")
    try:
        urgency = max(5, min(100, int(round(float(raw.get("urgency_score", 50))))))
    except (TypeError, ValueError):
        raise AIProviderError("AI returned invalid urgency_score.")
    try:
        conf = max(0.0, min(1.0, float(raw.get("confidence", 0.75))))
    except (TypeError, ValueError):
        raise AIProviderError("AI returned invalid confidence.")

    exp = raw.get("explanation")
    if isinstance(exp, list):
        reasons = [str(x).strip()[:200] for x in exp if str(x).strip()][:5]
    elif isinstance(exp, str) and exp.strip():
        reasons = [exp.strip()[:200]]
    else:
        reasons = [f"Classified by {provider}"]
    if not reasons:
        reasons = [f"Classified by {provider}"]

    priority = max(5, min(100, round(urgency * 0.85 + conf * 15.0)))
    return {
        "provider": provider,
        "external": True,
        "fallback_used": False,
        "used_image": used_image,
        "suggested_category": cat,
        "suggested_category_label": CATEGORY_LABELS[cat],
        "suggested_severity": sev,
        "urgency_score": urgency,
        "priority_score": priority,
        "confidence": round(conf, 2),
        "recommended_department": CATEGORY_DEPT_CODE.get(cat, "PUBLIC_WORKS"),
        "explanation": reasons,
    }


def _http_json_with_retry(
    request_factory: Callable[[], urllib.request.Request],
    *,
    timeout_s: float = 12.0,
    max_retries: int = 2,
    backoff_base: float = 0.25,
) -> dict[str, Any]:
    last_err: Exception | None = None
    attempts = max(1, int(max_retries) + 1)
    for attempt in range(attempts):
        try:
            req = request_factory()
            with urllib.request.urlopen(req, timeout=timeout_s) as resp:
                body = resp.read().decode("utf-8")
                return json.loads(body)
        except urllib.error.HTTPError as exc:
            last_err = exc
            if exc.code not in _RETRYABLE_HTTP_CODES or attempt == attempts - 1:
                raise AIProviderError(f"AI HTTP error {exc.code}: {exc.reason}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            last_err = exc
            if attempt == attempts - 1:
                raise AIProviderError(f"AI request failed: {exc}") from exc
        time.sleep(backoff_base * (2 ** attempt))
    raise AIProviderError(f"AI request failed after {attempts} attempts: {last_err}")


def classify_with_gemini(
    api_key: str,
    model: str,
    title: str,
    description: str,
    image_bytes: bytes | None = None,
    image_mime: str = "image/jpeg",
    timeout_s: float = 12.0,
    max_retries: int = 2,
) -> dict[str, Any]:
    if not api_key:
        raise AIProviderError("GEMINI_API_KEY is not configured.")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    parts: list[dict[str, Any]] = [
        {"text": f"{_SYSTEM_PROMPT}\n\nTitle: {title}\nDescription: {description}"}
    ]
    used_image = False
    if image_bytes:
        parts.append(
            {
                "inline_data": {
                    "mime_type": image_mime,
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }
            }
        )
        used_image = True
    payload = json.dumps(
        {
            "contents": [{"parts": parts}],
            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1},
        }
    ).encode("utf-8")

    def _build() -> urllib.request.Request:
        return urllib.request.Request(
            url,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": api_key,
            },
            method="POST",
        )

    data = _http_json_with_retry(_build, timeout_s=timeout_s, max_retries=max_retries)
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AIProviderError(f"Unexpected Gemini response envelope: {exc}") from exc
    return validate_and_normalize_response(_parse_json_block(text), f"gemini:{model}", used_image=used_image)


def classify_with_openai(
    api_key: str,
    model: str,
    title: str,
    description: str,
    image_bytes: bytes | None = None,
    image_mime: str = "image/jpeg",
    timeout_s: float = 12.0,
    max_retries: int = 2,
) -> dict[str, Any]:
    if not api_key:
        raise AIProviderError("OPENAI_API_KEY is not configured.")
    content: list[dict[str, Any]] = [
        {"type": "text", "text": f"Title: {title}\nDescription: {description}"}
    ]
    used_image = False
    if image_bytes:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        content.append(
            {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{b64}"}}
        )
        used_image = True
    payload = json.dumps(
        {
            "model": model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": content},
            ],
        }
    ).encode("utf-8")

    def _build() -> urllib.request.Request:
        return urllib.request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {api_key}",
            },
            method="POST",
        )

    data = _http_json_with_retry(_build, timeout_s=timeout_s, max_retries=max_retries)
    try:
        text = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise AIProviderError(f"Unexpected OpenAI response envelope: {exc}") from exc
    return validate_and_normalize_response(_parse_json_block(text), f"openai:{model}", used_image=used_image)
