"""Lặp lại ngắt quãng (Leitner): từ trả lời sai quay lại sớm, từ đã thuộc giãn dần.

Mỗi từ ở một bậc. Đúng thì lên 1 bậc, sai thì về bậc 0; bậc quyết định bao nhiêu ngày nữa hỏi lại.
Kết quả lấy từ poll_answer mà Telegram gửi về khi bạn chọn đáp án.
"""
import json
from datetime import date

from .store import Store

INTERVALS = (1, 3, 7, 14, 30, 60)  # số ngày chờ ứng với bậc 0..5
MASTERED = 4                       # từ bậc này trở lên coi là đã thuộc
NO_ANSWER_DAYS = 2                 # đã hỏi mà không trả lời: hẹn lại sau ngần này ngày
POLL_TTL = 30 * 86400              # nhớ poll 30 ngày; trả lời muộn hơn thì không tính
HARD_POOL = 20                     # số từ đến hạn lâu nhất được xét khi chọn từ yếu


def remember_poll(store: Store, poll_id: str, ko: str, correct: int, today: date) -> None:
    """Gọi ngay sau khi gửi poll: nhớ poll hỏi từ nào, và hẹn lại phòng khi bạn không trả lời."""
    store.tx(
        ("SET", f"poll:{poll_id}", json.dumps({"ko": ko, "correct": correct}, ensure_ascii=False), "EX", POLL_TTL),
        # GT: chỉ dời hạn ra xa hơn, không kéo từ đã thuộc về sớm
        ("ZADD", "ko_due", "GT", today.toordinal() + NO_ANSWER_DAYS, ko),
    )


def record_answer(store: Store, poll_id: str, option_ids: list[int], today: date) -> str:
    if not option_ids:
        return "ignored: rút phiếu"
    raw = store.cmd("GETDEL", f"poll:{poll_id}")  # lấy xong xóa luôn: Telegram gửi lại cũng không tính 2 lần
    if not raw:
        return "ignored: poll lạ hoặc đã tính"
    poll = json.loads(raw)
    ko, right = poll["ko"], option_ids == [poll["correct"]]

    box = int(store.cmd("HGET", "ko_box", ko) or 0)
    box = min(box + 1, len(INTERVALS) - 1) if right else 0
    commands = [
        ("HSET", "ko_box", ko, box),
        ("ZADD", "ko_due", today.toordinal() + INTERVALS[box], ko),
        ("INCR", "stat_right" if right else "stat_wrong"),
    ]
    if not right:
        commands.append(("ZINCRBY", "ko_wrong", 1, ko))
    store.tx(*commands)
    return f"ok: {'đúng' if right else 'sai'}, hỏi lại sau {INTERVALS[box]} ngày"


def count_due(store: Store, today: date) -> int:
    return store.cmd("ZCOUNT", "ko_due", "-inf", today.toordinal()) or 0


def due_words(store: Store, today: date) -> list[str]:
    """Các từ đến hạn, từ yếu nhất (bậc thấp) lên trước."""
    kos = store.cmd("ZRANGEBYSCORE", "ko_due", "-inf", today.toordinal(), "LIMIT", 0, HARD_POOL) or []
    if not kos:
        return []
    boxes = dict(zip(kos, store.cmd("HMGET", "ko_box", *kos)))
    return sorted(kos, key=lambda ko: int(boxes[ko] or 0))  # sort ổn định: cùng bậc thì hạn cũ hơn trước


def hardest(store: Store, k: int) -> list[str]:
    """Các từ sai nhiều nhất mà bạn vẫn chưa thuộc."""
    kos = store.cmd("ZREVRANGE", "ko_wrong", 0, HARD_POOL - 1) or []
    if not kos:
        return []
    boxes = store.cmd("HMGET", "ko_box", *kos)
    return [ko for ko, box in zip(kos, boxes) if int(box or 0) < MASTERED][:k]
