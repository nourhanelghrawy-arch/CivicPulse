"""AI Service orchestrator with transparent external-to-local fallback (Agent 10)."""
from __future__ import annotations

from typing import Any

from ..config import Config
from ..logger import JsonLogger
from .local_engine import classify_and_score, compute_hotspots, detect_duplicates
from .providers import classify_with_gemini, classify_with_openai


class AIService:
    def __init__(self, config: Config, logger: JsonLogger):
        self.config = config
        self.logger = logger

    def status(self) -> dict[str, Any]:
        if self.config.gemini_api_key:
            return {
                "active_provider": f"gemini:{self.config.gemini_model}",
                "external_configured": True,
                "fallback_provider": "local-xai",
                "mode": "hybrid_external_with_fallback",
                "disclosure": "Using Google Gemini API with automatic explainable local fallback.",
            }
        if self.config.openai_api_key:
            return {
                "active_provider": f"openai:{self.config.openai_model}",
                "external_configured": True,
                "fallback_provider": "local-xai",
                "mode": "hybrid_external_with_fallback",
                "disclosure": "Using OpenAI API with automatic explainable local fallback.",
            }
        return {
            "active_provider": "local-xai",
            "external_configured": False,
            "fallback_provider": "local-xai",
            "mode": "local_explainable_fallback",
            "disclosure": (
                "No external AI credential configured (GEMINI_API_KEY / OPENAI_API_KEY). "
                "Running transparent local multimodal XAI classifier, duplicate detector, and equity scorer."
            ),
        }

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
        # Try configured external provider first
        if self.config.gemini_api_key:
            try:
                return classify_with_gemini(
                    self.config.gemini_api_key,
                    self.config.gemini_model,
                    title,
                    description,
                    image_bytes=image_bytes,
                    image_mime=image_mime,
                )
            except Exception as exc:
                self.logger.warn("ai_provider_fallback", provider="gemini", error=str(exc))
        elif self.config.openai_api_key:
            try:
                return classify_with_openai(
                    self.config.openai_api_key,
                    self.config.openai_model,
                    title,
                    description,
                    image_bytes=image_bytes,
                    image_mime=image_mime,
                )
            except Exception as exc:
                self.logger.warn("ai_provider_fallback", provider="openai", error=str(exc))

        return classify_and_score(
            title=title,
            description=description,
            image_bytes=image_bytes,
            filename=filename,
            district_open_count=district_open_count,
            nearby_cluster_count=nearby_cluster_count,
            user_category=user_category,
        )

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
