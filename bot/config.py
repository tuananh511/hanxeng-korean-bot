import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    telegram_token: str
    chat_id: str
    cron_secret: str
    webhook_secret: str
    gemini_key: str
    gemini_models: tuple[str, ...]
    redis_url: str
    redis_token: str
    level: str
    tts_voice: str
    force_mode: str


def _required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"Thiếu biến môi trường {name}")
    return value


def load_settings() -> Settings:
    # Hỗ trợ cả GEMINI_MODELS (nhiều model) lẫn GEMINI_MODEL (cũ)
    raw_models = os.environ.get("GEMINI_MODELS") or os.environ.get("GEMINI_MODEL", "")
    return Settings(
        telegram_token=_required("TELEGRAM_BOT_TOKEN"),
        chat_id=_required("TELEGRAM_CHAT_ID"),
        cron_secret=_required("CRON_SECRET"),
        webhook_secret=os.environ.get("WEBHOOK_SECRET", "").strip(),  # tùy chọn: chưa có thì nút bấm chưa hoạt động
        gemini_key=_required("GEMINI_API_KEY"),
        gemini_models=tuple(m.strip() for m in raw_models.split(",") if m.strip()),
        redis_url=_required("UPSTASH_REDIS_REST_URL"),
        redis_token=_required("UPSTASH_REDIS_REST_TOKEN"),
        level=os.environ.get("LEVEL", "").strip() or "TOPIK I (người mới bắt đầu)",
        tts_voice=os.environ.get("TTS_VOICE", "").strip() or "ko-KR-SunHiNeural",
        force_mode=os.environ.get("FORCE_MODE", "").strip().lower(),
    )
