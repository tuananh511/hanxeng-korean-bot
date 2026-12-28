"""Ôn cuối tuần bằng voice: nghe lại các từ học trong tuần và vài từ hay sai, không có câu hỏi."""
import html
from datetime import date

from .config import Settings
from .review import load_words
from .srs import hardest
from .store import Store
from .telegram import Telegram
from .tts import tts_many

RECAP_WEEKDAY = 6           # Chủ nhật (thứ Hai = 0)
RECAP_DAYS = 7
RECAP_MIN = 3               # ít hơn thì Chủ nhật vẫn như ngày thường
RECAP_MAX = 7               # số từ trong tuần, tối đa
RECAP_HARD = 3              # thêm tối đa bấy nhiêu từ hay sai
VI_VOICE = "vi-VN-HoaiMyNeural"


def recap_words(store: Store, today: date) -> list[str]:
    week = store.cmd("ZREVRANGEBYSCORE", "ko_learned", today.toordinal(),
                     today.toordinal() - RECAP_DAYS + 1, "LIMIT", 0, RECAP_MAX) or []
    return list(dict.fromkeys([*reversed(week), *hardest(store, RECAP_HARD)]))


def send_recap(cfg: Settings, store: Store, tg: Telegram, today: date) -> str | None:
    words = load_words(store, recap_words(store, today))
    if not words:
        return None

    audios = tts_many(
        [(w["ko"], cfg.tts_voice) for w in words] + [(w["vi"], VI_VOICE) for w in words]
    )
    clips = [
        ko + vi + ko  # Hàn, Việt, rồi Hàn lần nữa; mp3 nối thẳng được nên không cần ffmpeg
        for ko, vi in zip(audios[:len(words)], audios[len(words):])
        if ko and vi
    ]
    if not clips:
        raise RuntimeError("không tạo được audio ôn tuần")

    tg.voice(b"".join(clips), f"🎧 Ôn tuần: {len(clips)} từ. Nghe tiếng Hàn, đoán nghĩa trước khi nghe tiếng Việt nhé!")
    e = html.escape
    lines = "\n".join(
        f"• <b>{e(w['ko'])}</b> [{e(w['rom'])}]: <tg-spoiler>{e(w['vi'])}</tg-spoiler>" for w in words
    )
    tg.text(f"📋 Các từ vừa nghe (chạm để xem nghĩa):\n\n{lines}", html=True)
    return f"ok: ôn tuần {len(clips)} từ"
