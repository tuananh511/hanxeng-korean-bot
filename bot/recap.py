"""Ôn cuối tuần bằng voice: nghe lại các cụm học trong tuần và vài từ hay sai, không có câu hỏi."""
import html
from datetime import date

from .config import Settings
from .review import label, load_words
from .sound import romanize, spoken
from .srs import hardest
from .store import Store
from .telegram import Telegram
from .tts import EASY, NATURAL, tts_many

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

    items = [label(w) for w in words]
    n = len(items)
    audios = tts_many(
        [(ko, cfg.tts_voice, NATURAL) for ko, _ in items]
        + [(vi, VI_VOICE, NATURAL) for _, vi in items]
        + [(ko, cfg.tts_voice, EASY) for ko, _ in items]
    )
    clips = [
        ko + vi + (easy or ko) + ko  # Hàn, Việt, Hàn hơi chậm, Hàn; mp3 nối thẳng được nên không cần ffmpeg
        for ko, vi, easy in zip(audios[:n], audios[n:2 * n], audios[2 * n:])
        if ko and vi
    ]
    if not clips:
        raise RuntimeError("không tạo được audio ôn tuần")

    tg.voice(b"".join(clips), f"🎧 Ôn tuần: {len(clips)} cụm. Nghe tiếng Hàn, đoán nghĩa trước khi nghe tiếng Việt nhé!")
    e = html.escape
    lines = "\n".join(
        f"• <b>{e(ko)}</b> [{e(romanize(spoken(ko)))}]: <tg-spoiler>{e(vi)}</tg-spoiler>" for ko, vi in items
    )
    tg.text(f"📋 Các cụm vừa nghe (chạm để xem nghĩa):\n\n{lines}", html=True)
    return f"ok: ôn tuần {len(clips)} cụm"
