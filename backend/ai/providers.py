"""Optional external LLM/Vision REST adapters (Gemini / OpenAI) with zero dependencies (Agent 10)."""
from __future__ import annotations

import base64
import json
import urllib.error
import urllib.request
from typing import Any

from .local_engine import CATEGORIES, CATEGORY_DEPT_CODE, CATEGORY_LABELS

_SYSTEM_PROMPT = (
    "You are CivicPulse municipal triage AI. Analyze the infrastructure report and return ONLY valid JSON "
    "with keys: suggested_category (one of "
    + ", ".join(CATEGORIES)
    + "), suggested_severity (low|medium|high|critical), urgency_score (0-100 integer), "
    "confidence (0.0-1.0 float), explanation (array of 2-4 concise evidence strings)."
)


def _parse_json_block(text: str) -> dict[str, Any]:
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:].strip()
    return json.loads(cleaned)


def _normalize(raw: dict[str, Any], provider: str) -> dict[str, Any]:
    cat = str(raw.get("suggested_category", "other"))
    if cat not in CATEGORIES:
        cat = "other"
    sev = str(raw.get("suggested_severity", "medium")).lower()
    if sev not in ("low", "medium", "high", "critical"):
        sev = "medium"
    urgency = max(5, min(100, int(raw.get("urgency_score", 50))))
    conf = max(0.0, min(1.0, float(raw.get("confidence", 0.75))))
    exp = raw.get("explanation")
    if not isinstance(exp, list):
        exp = [str(exp)] if exp else [f"Classified by {provider}"]
    priority = max(5, min(100, round(urgency * 0.85 + conf * 15.0)))
    return {
        "provider": provider,
        "suggested_category": cat,
        "suggested_category_label": CATEGORY_LABELS[cat],
        "suggested_severity": sev,
        "urgency_score": urgency,
        "priority_score": priority,
        "confidence": round(conf, 2),
        "recommended_department": CATEGORY_DEPT_CODE.get(cat, "PUBLIC_WORKS"),
        "explanation": [str(x)[:200] for x in exp[:5]],
    }


def classify_with_gemini(
    api_key: str,
    model: str,
    title: str,
    description: str,
    image_bytes: bytes | None = None,
    image_mime: str = "image/jpeg",
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    parts: list[dict[str, Any]] = [
        {"text": f"{_SYSTEM_PROMPT}\n\nTitle: {title}\nDescription: {description}"}
    ]
    if image_bytes:
        parts.append(
            {
                "inline_data": {
                    "mime_type": image_mime,
                    "data": base64.b64encode(image_bytes).decode("ascii"),
                }
            }
        )
    payload = json.dumps({"contents": [{"parts": parts}]}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = data["candidates"][0]["content"]["parts"][0]["text"]
    return _normalize(_parse_json_block(text), f"gemini:{model}")


def classify_with_openai(
    api_key: str,
    model: str,
    title: str,
    description: str,
    image_bytes: bytes | None = None,
    image_mime: str = "image/jpeg",
    timeout_s: float = 10.0,
) -> dict[str, Any]:
    content: list[dict[str, Any]] = [
        {"type": "text", "text": f"Title: {title}\nDescription: {description}"}
    ]
    if image_bytes:
        b64 = base64.b64encode(image_bytes).decode("ascii")
        content.append(
            {"type": "image_url", "image_url": {"url": f"data:{image_mime};base64,{b64}"}}
        )
    payload = json.dumps(
        {
            "model": model,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": _SYSTEM_PROMPT},
                {"role": "user", "content": content},
            ],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    text = data["choices"][0]["message"]["content"]
    return _normalize(_parse_json_block(text), f"openai:{model}")
