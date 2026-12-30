"""AI Service orchestrator with Gemini -> OpenAI -> Local XAI fallback chain (Agent 10)."""
from __future__ import annotations

from typing import Any

from ..config import Config
from ..logger import JsonLogger
from .local_engine import classify_and_score, compute_hotspots, detect_duplicates
from .providers import classify_with_gemini, classify_with_openai


class AIService:
    def __init__(self, config: Config, logger: JsonLogger, metrics: Any = None):
        self.config = config
        self.logger = logger
        self.metrics = metrics

    def configured_providers(self) -> list[str]:
        providers: list[str] = []
        if self.config.gemini_api_key:
            providers.append(f"gemini:{self.config.gemini_model}")
        if self.config.openai_api_key:
            providers.append(f"openai:{self.config.openai_model}")
        return providers

    def status(self) -> dict[str, Any]:
        ext = self.configured_providers()
        if ext:
            return {
                "active_provider": ext[0],
                "configured_providers": ext,
                "external_configured": True,
                "fallback_provider": "local-xai",
                "mode": "hybrid_external_with_fallback",
                "vision_enabled": True,
                "disclosure": (
                    f"Primary AI provider: {ext[0]}"
                    + (f" (secondary: {ext[1]})" if len(ext) > 1 else "")
                    + " with automatic explainable local fallback (local-xai)."
                ),
            }
        return {
            "active_provider": "local-xai",
            "configured_providers": [],
            "external_configured": False,
            "fallback_provider": "local-xai",
            "mode": "local_explainable_fallback",
            "vision_enabled": True,
            "disclosure": (
                "No external AI credential configured (GEMINI_API_KEY / OPENAI_API_KEY). "
                "Running transparent local multimodal XAI classifier, duplicate detector, and equity scorer. "
                "Simulated or local results are always labeled 'local-xai'."
            ),
        }

    def _record(self, provider: str, outcome: str) -> None:
        if self.metrics is not None:
            self.metrics.record_ai(provider, outcome)

    def analyze_report(
        self,
        *,
        title: str,
        description: str,
        image_bytes: bytes | None = None,
        image_mime: str = "image/jpeg",
        filename: str = "",
        district_open_count: int = 0,
        nearby_cluster_count: int = 0,
        user_category: str | None = None,
    ) -> dict[str, Any]:
        attempted: list[dict[str, str]] = []
        if self.config.gemini_api_key:
            pname = f"gemini:{self.config.gemini_model}"
            try:
                res = classify_with_gemini(
                    self.config.gemini_api_key,
                    self.config.gemini_model,
                    title,
                    description,
                    image_bytes=image_bytes,
                    image_mime=image_mime,
                    timeout_s=self.config.ai_timeout_seconds,
                    max_retries=self.config.ai_max_retries,
                )
                self._record(pname, "ok")
                res["attempted_providers"] = [pname]
                res["fallback_used"] = False
                return res
            except Exception as exc:
                self._record(pname, "error")
                attempted.append({"provider": pname, "error": str(exc)[:180]})
                self.logger.warn("ai_provider_fallback", provider="gemini", error=str(exc))

        if self.config.openai_api_key:
            pname = f"openai:{self.config.openai_model}"
            try:
                res = classify_with_openai(
                    self.config.openai_api_key,
                    self.config.openai_model,
                    title,
                    description,
                    image_bytes=image_bytes,
                    image_mime=image_mime,
                    timeout_s=self.config.ai_timeout_seconds,
                    max_retries=self.config.ai_max_retries,
                )
                self._record(pname, "ok")
                res["attempted_providers"] = [a["provider"] for a in attempted] + [pname]
                res["fallback_used"] = bool(attempted)
                if attempted:
                    res["explanation"].append(
                        f"Switched from {attempted[0]['provider']} due to provider error."
                    )
                return res
            except Exception as exc:
                self._record(pname, "error")
                attempted.append({"provider": pname, "error": str(exc)[:180]})
                self.logger.warn("ai_provider_fallback", provider="openai", error=str(exc))

        local_res = classify_and_score(
            title=title,
            description=description,
            image_bytes=image_bytes,
            filename=filename,
            district_open_count=district_open_count,
            nearby_cluster_count=nearby_cluster_count,
            user_category=user_category,
        )
        local_res["external"] = False
        local_res["fallback_used"] = bool(attempted)
        local_res["used_image"] = bool(image_bytes)
        local_res["attempted_providers"] = [a["provider"] for a in attempted] + ["local-xai"]
        if attempted:
            failed_names = ", ".join(a["provider"] for a in attempted)
            local_res["explanation"].append(
                f"External provider unavailable ({failed_names}); used transparent local-xai fallback."
            )
        self._record("local-xai", "fallback" if attempted else "ok")
        return local_res

    def find_duplicates(
        self,
        *,
        title: str,
        description: str,
        category: str,
        latitude: float,
        longitude: float,
        perceptual_hash: str,
        candidates: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return detect_duplicates(
            title=title,
            description=description,
            category=category,
            latitude=latitude,
            longitude=longitude,
            perceptual_hash=perceptual_hash,
            candidates=candidates,
        )

    def hotspots(self, incidents: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return compute_hotspots(incidents)
