"""Lệnh gõ trong chat: /hoc (học thêm), /tiendo (xem tiến độ), /model (chọn model Gemini), /help."""
import json
from datetime import date

from . import models, srs
from .config import Settings
from .exam import EXAM_MIN, learned_since_exam, learned_total
from .gemini import GeminiClient, GeminiError
from .lesson import start_lesson
from .review import count_waiting, label, load_words
from .store import DONE_TTL, Store, acquire, release
from .telegram import Telegram, TelegramError

EXTRA_MAX = 5  # số bài học thêm tối đa mỗi ngày: học dồn thì sẽ dồn cả bài ôn
COMMANDS = {  # hiện khi gõ "/" trong Telegram, và trong /help
    "hoc": "Học thêm 1 cụm ngay",
    "tiendo": "Xem tiến độ",
    "model": "Đổi model Gemini soạn bài",
}
HELP = "🇰🇷 Mỗi sáng mình sẽ gửi bài học hoặc bài kiểm tra ngắn.\n\n" + "\n".join(
    f"/{name}: {text}" for name, text in COMMANDS.items())


def sync_menu(store: Store, tg: Telegram) -> None:
    """Đăng ký menu lệnh với Telegram khi COMMANDS đổi, để deploy xong không phải chạy script nào."""
    current = json.dumps(COMMANDS, ensure_ascii=False)
    if store.cmd("GET", "command_menu") == current:
        return
    try:
        tg.set_commands(COMMANDS)
    except TelegramError:
        return  # chỉ là hiển thị; lần sau thử lại
    store.cmd("SET", "command_menu", current)


def handle_command(
    cfg: Settings, store: Store, tg: Telegram, gemini: GeminiClient | None,
    text: str, update_id, today: date,
) -> str:
    first, _, argument = text.strip().partition(" ")
    command = first.split("@")[0].lower()
    typed_model = not command.startswith("/") and bool(text.strip()) and models.is_waiting(store)
    if not command.startswith("/") and not typed_model:
        return "ignored"
    # Telegram gửi lại cùng một tin nếu lần trước trả lời chậm: chỉ xử lý 1 lần
    if not acquire(store, f"update:{update_id}"):
        return "duplicate"

    if typed_model:  # vừa gõ /model, tin này là tên model
        return models.choose_by_text(cfg, store, tg, text)
    if command == "/hoc":
        return _extra_lesson(cfg, store, tg, gemini, today)
    if command == "/tiendo":
        tg.text(progress(store, today))
        return "ok: tiến độ"
    if command == "/model":
        return models.choose_by_text(cfg, store, tg, argument) if argument.strip() else models.ask(cfg, store, tg)
    tg.text(HELP)
    return "ok: help"


def _extra_lesson(cfg, store, tg, gemini, today: date) -> str:
    count_key = f"extra:{today.isoformat()}"
    if int(store.cmd("GET", count_key) or 0) >= EXTRA_MAX:
        tg.text(f"Hôm nay bạn đã học thêm {EXTRA_MAX} cụm rồi, giỏi quá! Để đầu óc nghỉ, mai học tiếp nhé 😊")
        return "limit"
    if not acquire(store, "extra_running"):
        tg.text("⏳ Mình đang soạn một bài rồi, đợi chút nhé.")
        return "busy"
    try:
        tg.text("⏳ Đang soạn bài mới…")
        result = start_lesson(cfg, store, tg, gemini)
        store.tx(("INCR", count_key), ("EXPIRE", count_key, DONE_TTL))
        return result
    except Exception as ex:
        tg.text(ex.hint if isinstance(ex, GeminiError) else "⚠️ Soạn bài bị lỗi. Gõ /hoc để thử lại nhé.")
        raise
    finally:
        release(store, "extra_running")


def progress(store: Store, today: date) -> str:
    total = learned_total(store)
    if not total:
        return "Bạn chưa học từ nào. Gõ /hoc để bắt đầu nhé!"

    boxes = store.cmd("HVALS", "ko_box") or []
    mastered = sum(int(b) >= srs.MASTERED for b in boxes)
    right, wrong = (int(n or 0) for n in store.cmd("MGET", "stat_right", "stat_wrong"))
    lines = [
        "📊 Tiến độ của bạn",
        "",
        f"📚 Đã học: {total} từ",
        f"🏆 Đã thuộc: {mastered} từ",
        f"⏰ Đang chờ ôn: {count_waiting(store, today)} từ",
    ]
    if right + wrong:
        lines.append(f"🎯 Trả lời đúng: {right}/{right + wrong} ({round(100 * right / (right + wrong))}%)")
    left = EXAM_MIN - learned_since_exam(store)
    lines.append(f"📝 Kiểm tra tổng: còn {left} từ nữa" if left > 0 else "📝 Kiểm tra tổng: sắp tới rồi!")
    hard = load_words(store, srs.hardest(store, 3))
    if hard:
        lines += ["", "💪 Hay nghe nhầm:", *(f"• {ko} = {vi}" for ko, vi in map(label, hard))]
    return "\n".join(lines)
