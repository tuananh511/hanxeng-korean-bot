"""Kiểm tra nhanh: hỏi bằng audio các cụm mới học chưa kiểm tra và các cụm đến hạn ôn lại."""
import json
import random
from datetime import date

from . import srs, util
from .config import Settings
from .sound import romanize, spoken
from .store import Store
from .telegram import Telegram
from .tts import EASY, NATURAL, tts_many

REVIEW_MAX = 4   # tối đa số từ mỗi lần kiểm tra (giữ bài trong khoảng 1 phút)
REVIEW_NEW = 2   # khi có nhiều từ đến hạn, vẫn dành ngần này chỗ cho từ mới học


def load_words(store: Store, kos: list[str]) -> list[dict]:
    """Đọc dữ liệu nhiều từ trong 1 lệnh; bỏ qua từ không còn dữ liệu."""
    if not kos:
        return []
    return [json.loads(raw) for raw in store.cmd("HMGET", "words", *kos) if raw]


def label(w: dict) -> tuple[str, str]:
    """(tiếng Hàn, nghĩa) để hiện hay đọc lại: cả cụm nếu có, không thì từ rời."""
    return (w["phrase"], w["phrase_vi"]) if w.get("phrase") else (w["ko"], w["vi"])


def count_waiting(store: Store, today: date) -> int:
    """Số từ đang chờ: mới học chưa kiểm tra + đến hạn ôn lại."""
    return (store.cmd("LLEN", "ko_untested") or 0) + srs.count_due(store, today)


def pick_words(store: Store, today: date) -> list[str]:
    new = store.cmd("LRANGE", "ko_untested", 0, REVIEW_MAX - 1) or []
    due = [ko for ko in srs.due_words(store, today) if ko not in new]
    slots_new = max(REVIEW_NEW, REVIEW_MAX - len(due))
    return (new[:slots_new] + due)[:REVIEW_MAX]


def make_question(w: dict, box: int) -> dict:
    """Câu hỏi khó dần theo bậc: ko (nghe gì), rate (tốc độ), vi (đáp án đúng), wrong (đáp án nhiễu).

    Bậc 0: cụm đã học, đọc hơi chậm. Bậc 1: cụm gốc hoặc cụm thay từ, tốc độ thật, phải nghe ra từ nào khác.
    Từ bậc 2: câu mới có từ khóa, chưa từng nghe. Từ học trước bản 0.7 chưa có cụm thì vẫn hỏi từ rời.
    """
    if not w.get("phrase"):
        return {"ko": w["ko"], "rate": EASY, "vi": w["vi"], "wrong": w["wrong_vi"]}
    if box <= 0:
        return {"ko": w["phrase"], "rate": EASY, "vi": w["phrase_vi"], "wrong": w["wrong_phrase_vi"]}
    if box == 1:
        variants = [{"ko": w["phrase"], "vi": w["phrase_vi"]}, *w["swaps"]]
        asked = random.choice(variants)
        return {**asked, "rate": NATURAL, "wrong": [v["vi"] for v in variants if v is not asked]}
    return {"ko": w["new_ko"], "rate": NATURAL, "vi": w["new_vi"], "wrong": w["wrong_new_vi"]}


def ask_words(cfg: Settings, store: Store, tg: Telegram, words: list[dict]) -> None:
    """Gửi mỗi từ 1 voice + 1 poll nghe chọn nghĩa (dùng chung cho kiểm tra nhanh và kiểm tra tổng)."""
    today = util.today_vn()
    random.shuffle(words)
    boxes = store.cmd("HMGET", "ko_box", *(w["ko"] for w in words))
    questions = [make_question(w, int(box or 0)) for w, box in zip(words, boxes)]
    audios = tts_many([(q["ko"], cfg.tts_voice, q["rate"]) for q in questions])
    for i, (w, q, audio) in enumerate(zip(words, questions, audios), 1):
        options = [*q["wrong"], q["vi"]]
        random.shuffle(options)
        correct = options.index(q["vi"])
        if audio:
            tg.voice(audio, f"🎧 Câu {i}/{len(words)}")
            question = f"🎧 Câu {i}/{len(words)}: nghĩa là gì?"
        else:
            question = f"Câu {i}/{len(words)}: '{q['ko']}' nghĩa là gì?"
        poll_id = tg.quiz(question, options, correct, f"{q['ko']} [{romanize(spoken(q['ko']))}] = {q['vi']}")
        srs.remember_poll(store, poll_id, w["ko"], correct, today)


def send_review(cfg: Settings, store: Store, tg: Telegram, today: date) -> str | None:
    """Trả về mô tả kết quả, hoặc None nếu không có từ nào để kiểm tra."""
    kos = pick_words(store, today)
    if not kos:
        return None
    words = load_words(store, kos)
    if words:
        tg.text(f"🧠 Kiểm tra nhanh {len(words)} câu. Nghe và chọn nghĩa đúng nhé!")
        ask_words(cfg, store, tg, words)

    known = {w["ko"] for w in words}
    store.tx(
        *(("LREM", "ko_untested", 0, ko) for ko in kos),
        *(("ZREM", "ko_due", ko) for ko in kos if ko not in known),  # dọn mục hỏng
    )
    return f"ok: kiểm tra nhanh {len(words)} từ" if words else None
