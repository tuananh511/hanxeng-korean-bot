"""Kiểm tra nhanh: hỏi bằng audio các từ mới học chưa kiểm tra và các từ đến hạn ôn lại."""
import json
import random
from datetime import date

from . import srs, util
from .config import Settings
from .store import Store
from .telegram import Telegram
from .tts import tts_many

REVIEW_MAX = 4   # tối đa số từ mỗi lần kiểm tra (giữ bài trong khoảng 1 phút)
REVIEW_NEW = 2   # khi có nhiều từ đến hạn, vẫn dành ngần này chỗ cho từ mới học


def load_words(store: Store, kos: list[str]) -> list[dict]:
    """Đọc dữ liệu nhiều từ trong 1 lệnh; bỏ qua từ không còn dữ liệu."""
    if not kos:
        return []
    return [json.loads(raw) for raw in store.cmd("HMGET", "words", *kos) if raw]


def count_waiting(store: Store, today: date) -> int:
    """Số từ đang chờ: mới học chưa kiểm tra + đến hạn ôn lại."""
    return (store.cmd("LLEN", "ko_untested") or 0) + srs.count_due(store, today)


def pick_words(store: Store, today: date) -> list[str]:
    new = store.cmd("LRANGE", "ko_untested", 0, REVIEW_MAX - 1) or []
    due = [ko for ko in srs.due_words(store, today) if ko not in new]
    slots_new = max(REVIEW_NEW, REVIEW_MAX - len(due))
    return (new[:slots_new] + due)[:REVIEW_MAX]


def ask_words(cfg: Settings, store: Store, tg: Telegram, words: list[dict]) -> None:
    """Gửi mỗi từ 1 voice + 1 poll nghe chọn nghĩa (dùng chung cho kiểm tra nhanh và kiểm tra tổng)."""
    today = util.today_vn()
    random.shuffle(words)
    audios = tts_many([(w["ko"], cfg.tts_voice) for w in words])
    for i, (w, audio) in enumerate(zip(words, audios), 1):
        options = list(w["wrong_vi"]) + [w["vi"]]
        random.shuffle(options)
        correct = options.index(w["vi"])
        if audio:
            tg.voice(audio, f"🎧 Từ {i}/{len(words)}")
            question = f"🎧 Từ {i}/{len(words)}: nghĩa là gì?"
        else:
            question = f"Từ {i}/{len(words)}: '{w['ko']}' nghĩa là gì?"
        poll_id = tg.quiz(question, options, correct, f"{w['ko']} [{w['rom']}] = {w['vi']}")
        srs.remember_poll(store, poll_id, w["ko"], correct, today)


def send_review(cfg: Settings, store: Store, tg: Telegram, today: date) -> str | None:
    """Trả về mô tả kết quả, hoặc None nếu không có từ nào để kiểm tra."""
    kos = pick_words(store, today)
    if not kos:
        return None
    words = load_words(store, kos)
    if words:
        tg.text(f"🧠 Kiểm tra nhanh {len(words)} từ. Nghe và chọn nghĩa đúng nhé!")
        ask_words(cfg, store, tg, words)

    known = {w["ko"] for w in words}
    store.tx(
        *(("LREM", "ko_untested", 0, ko) for ko in kos),
        *(("ZREM", "ko_due", ko) for ko in kos if ko not in known),  # dọn mục hỏng
    )
    return f"ok: kiểm tra nhanh {len(words)} từ" if words else None
