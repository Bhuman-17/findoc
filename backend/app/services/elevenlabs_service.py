from __future__ import annotations

import re
from typing import Any

import httpx

from app.core.settings import settings


class ElevenLabsService:
    """Backend-only ElevenLabs gateway for FinDoc voice UX.

    The API key never leaves FastAPI. Browser clients receive only single-use
    Scribe tokens, short-lived signed ElevenAgents URLs, or synthesized audio.
    """

    base_url = "https://api.elevenlabs.io/v1"

    @property
    def configured(self) -> bool:
        return bool(settings.elevenlabs_enabled and settings.elevenlabs_api_key)

    @property
    def tts_configured(self) -> bool:
        return bool(self.configured and settings.elevenlabs_voice_id)

    @property
    def agent_configured(self) -> bool:
        return bool(self.configured and settings.elevenlabs_agent_id)

    def _headers(self) -> dict[str, str]:
        if not self.configured:
            raise RuntimeError("ElevenLabs is not configured")
        return {"xi-api-key": settings.elevenlabs_api_key}

    async def status(self, probe: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "enabled": bool(settings.elevenlabs_enabled),
            "configured": self.configured,
            "backend": True,
            "stt_configured": self.configured,
            "microphone": "browser_permission_requested_on_click",
            "capabilities": {"stt": self.configured, "tts": self.tts_configured, "agent": self.agent_configured},
            "tts_configured": self.tts_configured,
            "agent_configured": self.agent_configured,
            "stt_model": settings.elevenlabs_stt_model,
            "tts_model": settings.elevenlabs_tts_model,
            "provider": "ElevenLabs",
        }
        if not probe or not self.configured:
            return out
        async with httpx.AsyncClient(timeout=10, follow_redirects=True) as client:
            if settings.elevenlabs_agent_id:
                try:
                    r = await client.get(
                        f"{self.base_url}/convai/agents/{settings.elevenlabs_agent_id}",
                        headers=self._headers(),
                    )
                    out["agent_reachable"] = r.is_success
                    if r.is_success:
                        payload = r.json()
                        out["agent_name"] = payload.get("name")
                        configured_voice = (((payload.get("conversation_config") or {}).get("tts") or {}).get("voice_id"))
                        out["agent_voice_matches"] = (not settings.elevenlabs_voice_id) or configured_voice == settings.elevenlabs_voice_id
                except Exception as exc:
                    out["agent_reachable"] = False
                    out["agent_error"] = type(exc).__name__
            if settings.elevenlabs_voice_id:
                try:
                    r = await client.get(
                        f"{self.base_url}/voices/{settings.elevenlabs_voice_id}",
                        headers=self._headers(),
                    )
                    out["voice_reachable"] = r.is_success
                    if r.is_success:
                        out["voice_name"] = r.json().get("name")
                except Exception as exc:
                    out["voice_reachable"] = False
                    out["voice_error"] = type(exc).__name__
        return out

    async def scribe_token(self) -> str:
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
            r = await client.post(
                f"{self.base_url}/single-use-token/realtime_scribe",
                headers=self._headers(),
            )
            r.raise_for_status()
            token = str(r.json().get("token") or "")
            if not token:
                raise RuntimeError("ElevenLabs did not return a Scribe token")
            return token

    async def signed_agent_url(self) -> str:
        if not settings.elevenlabs_agent_id:
            raise RuntimeError("ELEVENLABS_AGENT_ID is not configured")
        async with httpx.AsyncClient(timeout=12, follow_redirects=True) as client:
            r = await client.get(
                f"{self.base_url}/convai/conversation/get-signed-url",
                params={"agent_id": settings.elevenlabs_agent_id},
                headers=self._headers(),
            )
            r.raise_for_status()
            signed = str(r.json().get("signed_url") or "")
            if not signed:
                raise RuntimeError("ElevenLabs did not return a signed conversation URL")
            return signed

    async def synthesize(self, text: str) -> bytes:
        if not self.tts_configured:
            raise RuntimeError("ELEVENLABS_VOICE_ID is not configured")
        clean = spoken_text(text)
        if not clean:
            raise RuntimeError("There is no speakable response text")
        async with httpx.AsyncClient(timeout=45, follow_redirects=True) as client:
            r = await client.post(
                f"{self.base_url}/text-to-speech/{settings.elevenlabs_voice_id}",
                params={"output_format": settings.elevenlabs_tts_output_format},
                headers={**self._headers(), "Content-Type": "application/json"},
                json={"text": clean, "model_id": settings.elevenlabs_tts_model},
            )
            r.raise_for_status()
            return r.content


def spoken_text(text: str, max_chars: int = 1050) -> str:
    """Convert an evidence-heavy Markdown answer into natural speech.

    This is deliberately deterministic: it never creates new financial claims.
    """
    value = str(text or "")
    value = re.sub(r"```.*?```", " " , value, flags=re.S)
    value = re.sub(r"\[(?:S|D|M)\d+\]", "", value)
    value = re.sub(r"^#{1,6}\s*", "", value, flags=re.M)
    value = value.replace("**", "").replace("__", "").replace("`", "")
    value = re.sub(r"^\s*[-*•]\s+", "", value, flags=re.M)
    value = re.sub(r"\|[- :|]+\|", " ", value)
    value = value.replace("|", "; " )
    value = re.sub(r"\s+", " ", value).strip()
    if len(value) <= max_chars:
        return value
    cut = value[:max_chars]
    last = max(cut.rfind(". "), cut.rfind("; "), cut.rfind(", "))
    if last > max_chars * 0.65:
        cut = cut[: last + 1]
    return cut.rstrip() + "…"


elevenlabs_voice = ElevenLabsService()
