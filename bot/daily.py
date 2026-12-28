"""Việc chạy mỗi sáng (cron-job.org gọi): chọn học, kiểm tra nhanh, kiểm tra tổng hoặc ôn cuối tuần.

Kiểm tra nhanh gửi thẳng; các chế độ khác gửi lời mời kèm nút bấm.
"""
import random
from datetime import date

from . import util
from .config import Settings
from .exam import EXAM_MIN, learned_since_exam, learned_total
from .recap import RECAP_MIN, RECAP_WEEKDAY, recap_words
from .review import REVIEW_MAX, count_waiting, send_review
from .store import Store, acquire, finish, release
from .telegram import Telegram

LEARN = "learn"
REVIEW = "review"
EXAM = "exam"
RECAP = "recap"
REVIEW_PROB = 0.5   # xác suất chọn kiểm tra nhanh khi có từ đang chờ
REVIEW_FORCE = 8    # tổng số từ chờ (mới học + đến hạn ôn) tới mức này thì bắt buộc kiểm tra
EXAM_PROB = 0.25    # xác suất mỗi sáng là ngày kiểm tra tổng, khi đã đủ EXAM_MIN từ mới
EXAM_FORCE = 15     # học thêm tới ngần này từ mà chưa gặp ngày kiểm tra tổng thì bắt buộc


def choose_mode(untested: int, rng: random.Random, since_exam: int = 0, waiting: int = 0) -> str:
    """untested: từ mới học chưa kiểm tra; waiting: gồm cả từ đến hạn ôn lại."""
    waiting = max(waiting, untested)
    if since_exam >= EXAM_MIN and (since_exam >= EXAM_FORCE or rng.random() < EXAM_PROB):
        return EXAM  # đủ bài đã học: ngẫu nhiên có ngày kiểm tra tổng
    if waiting <= 0:
        return LEARN  # chưa có gì để kiểm tra
    if untested >= REVIEW_MAX or waiting >= REVIEW_FORCE:
        return REVIEW  # chờ quá nhiều từ: bắt buộc kiểm tra
    return REVIEW if rng.random() < REVIEW_PROB else LEARN


def invite_rows(day: str):
    return [[("📚 Học luôn", f"learn:{day}"), ("😴 Để hôm khác", f"skip:{day}")]]


def exam_invite_rows(day: str):
    return [[("📝 Làm bài ngay", f"exam:{day}"), ("😴 Để hôm khác", f"skip:{day}")]]


def recap_invite_rows(day: str):
    return [
        [("🎧 Nghe ôn", f"recap:{day}"), ("📚 Học từ mới", f"learn:{day}")],
        [("😴 Để hôm khác", f"skip:{day}")],
    ]


def _send_invite(store: Store, tg: Telegram, today: str) -> str:
    n = (store.cmd("SCARD", "ko_seen") or 0) + 1
    tg.text(
        f"☀️ Chào buổi sáng! Hôm nay bạn có hứng học từ mới #{n} không?",
        rows=invite_rows(today),
    )
    return f"ok: đã gửi lời mời học từ #{n}"


def _send_exam_invite(store: Store, tg: Telegram, today: str) -> str | None:
    total = learned_total(store)
    if total <= 0:
        return None  # chưa học từ nào thì không có gì để kiểm tra tổng
    tg.text(
        f"☀️ Chào buổi sáng! Hôm nay là ngày TỔNG KIỂM TRA 📝\n"
        f"Mình sẽ hỏi ngẫu nhiên trong {total} từ bạn đã học, nghe và chọn nghĩa đúng. "
        "Bạn sẵn sàng chưa?",
        rows=exam_invite_rows(today),
    )
    return f"ok: đã gửi lời mời kiểm tra tổng ({total} từ)"


def _send_recap_invite(store: Store, tg: Telegram, today: date) -> str | None:
    count = len(recap_words(store, today))
    if not count:
        return None
    tg.text(
        f"☀️ Cuối tuần rồi! Nghe lại {count} từ của tuần này nhé? Chỉ nghe thôi, không có câu hỏi 😌",
        rows=recap_invite_rows(today.isoformat()),
    )
    return f"ok: đã gửi lời mời ôn tuần ({count} từ)"


def run_daily(cfg: Settings, store: Store | None = None, tg: Telegram | None = None) -> str:
    store = store or Store(cfg.redis_url, cfg.redis_token)
    tg = tg or Telegram(cfg.telegram_token, cfg.chat_id)

    today = util.today_vn()
    sent_key = f"sent:{today.isoformat()}"
    if not acquire(store, sent_key):
        return "skip: hôm nay đã gửi hoặc đang gửi"
    try:
        result = _run_mode(cfg, store, tg, today)
    except Exception:
        release(store, sent_key)  # để job dự phòng thử lại
        raise
    finish(store, sent_key)
    return result


def _run_mode(cfg: Settings, store: Store, tg: Telegram, today: date) -> str:
    if cfg.force_mode in (LEARN, REVIEW, EXAM, RECAP):
        mode = cfg.force_mode
    elif today.weekday() == RECAP_WEEKDAY and len(recap_words(store, today)) >= RECAP_MIN:
        mode = RECAP
    else:
        # seed theo ngày: chạy lại vẫn cùng kết quả
        mode = choose_mode(
            store.cmd("LLEN", "ko_untested") or 0,
            random.Random(today.isoformat()),
            learned_since_exam(store),
            count_waiting(store, today),
        )

    result = None
    if mode == EXAM:
        result = _send_exam_invite(store, tg, today.isoformat())
    elif mode == REVIEW:
        result = send_review(cfg, store, tg, today)
    elif mode == RECAP:
        result = _send_recap_invite(store, tg, today)
    if result is None:  # chế độ học, hoặc không có gì để kiểm tra
        result = _send_invite(store, tg, today.isoformat())
    return result
