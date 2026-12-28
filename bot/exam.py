"""Kiểm tra tổng: hỏi ngẫu nhiên trong TOÀN BỘ từ đã học (không chỉ các từ mới).

Đủ điều kiện khi đã học thêm >= EXAM_MIN từ kể từ lần kiểm tra tổng trước. Ngày nào trong số
đó là ngày kiểm tra tổng thì chọn ngẫu nhiên (xem bot/daily.py). Bài chạy qua nút bấm (webhook)
nên không vướng giới hạn ~30 giây của cron-job.org.
"""
from .config import Settings
from .review import ask_words, load_words
from .store import Store
from .telegram import Telegram

EXAM_MIN = 10        # đã học thêm ít nhất bấy nhiêu từ kể từ lần kiểm tra tổng trước thì mới có thể có bài tổng
EXAM_QUESTIONS = 10  # số câu mỗi bài tổng (giữ bài trong tầm vài phút)


def learned_total(store: Store) -> int:
    return store.cmd("SCARD", "ko_seen") or 0


def learned_since_exam(store: Store) -> int:
    """Số từ đã học thêm kể từ lần kiểm tra tổng gần nhất (chưa từng kiểm tra tổng thì tính từ đầu)."""
    base = int(store.cmd("GET", "exam_base") or 0)
    return max(0, learned_total(store) - base)


def pick_words(store: Store, k: int = EXAM_QUESTIONS) -> list[dict]:
    return load_words(store, store.cmd("SRANDMEMBER", "ko_seen", k) or [])


def send_exam(cfg: Settings, store: Store, tg: Telegram) -> str | None:
    """Trả về mô tả kết quả, hoặc None nếu chưa có từ nào để kiểm tra."""
    total = learned_total(store)
    words = pick_words(store)
    if not words:
        return None

    tg.text(
        f"📝 TỔNG KIỂM TRA! {len(words)} câu ngẫu nhiên trong {total} từ bạn đã học. "
        "Nghe và chọn nghĩa đúng nhé, cố lên! 💪"
    )
    ask_words(cfg, store, tg, words)
    tg.text("🏁 Hết bài rồi! Kéo lên xem lại các câu sai (đáp án và giải thích hiện ngay sau khi bạn chọn).")

    # chỉ ghi trạng thái sau khi gửi xong; từ đã hỏi thì không cần kiểm tra nhanh nữa
    store.tx(
        ("SET", "exam_base", str(total)),
        *(("LREM", "ko_untested", 0, w["ko"]) for w in words),
    )
    return f"ok: kiểm tra tổng {len(words)}/{total} từ"
