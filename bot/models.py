"""Lệnh /model: chọn model Gemini ngay trong chat, từ danh sách Google đang mở cho key này.

Lựa chọn nằm ở Redis và được ưu tiên hơn GEMINI_MODELS. Model đã chọn mà lỗi thì vẫn chuyển sang các model sau.
"""
import requests

from .config import Settings
from .gemini import available_models, model_kind, try_model
from .store import Store
from .telegram import Telegram

KEY = "gemini_model"
AUTO = "auto"        # nút "Tự động": bỏ lựa chọn, quay về GEMINI_MODELS hoặc Flash mới nhất
PER_KIND = 3         # mỗi dòng (flash, flash-lite, pro) chỉ hiện ngần này bản mới nhất


def preferred(cfg: Settings, store: Store) -> tuple[str, ...]:
    """Thứ tự model để thử: bạn chọn bằng /model, rồi GEMINI_MODELS. Trống thì GeminiClient tự tìm."""
    chosen = store.cmd("GET", KEY)
    return tuple(dict.fromkeys([*([chosen] if chosen else []), *cfg.gemini_models]))


def send_menu(cfg: Settings, store: Store, tg: Telegram) -> str:
    try:
        names = available_models(cfg.gemini_key)
    except requests.RequestException:
        names = []
    if not names:
        tg.text("⚠️ Chưa lấy được danh sách model từ Google. Lát nữa gõ /model lại nhé.")
        return "failed: không có danh sách model"

    shown, count = [], {}
    for name in names:  # đã xếp mới nhất trước
        kind = model_kind(name)
        count[kind] = count.get(kind, 0) + 1
        if count[kind] <= PER_KIND:
            shown.append(name)

    chosen = store.cmd("GET", KEY)
    if chosen:
        current = f"{chosen} (bạn chọn)"
        if chosen not in names:
            current += "\n⚠️ Google không còn liệt kê model này, bạn nên chọn cái khác."
    elif cfg.gemini_models:
        current = f"{cfg.gemini_models[0]} (theo GEMINI_MODELS)"
    else:
        current = "tự động, bản Flash mới nhất"
    rows = [[(("✅ " if name == chosen else "") + name, f"model:{name}")] for name in shown]
    rows.append([(("" if chosen else "✅ ") + "🔄 Tự động", f"model:{AUTO}")])
    tg.text(
        f"🤖 Model soạn bài: {current}\n\n"
        "Chọn model khác:\n"
        "• flash: cân bằng, nên dùng để soạn bài\n"
        "• flash-lite: nhẹ hơn, thường được nhiều lượt miễn phí hơn\n"
        "• pro: mạnh nhất, có thể không có lượt miễn phí\n\n"
        "Chọn xong mình gọi thử 1 lần để chắc là dùng được.",
        rows=rows,
    )
    return f"ok: menu {len(shown)} model"


def choose(cfg: Settings, store: Store, tg: Telegram, callback_id: str, message_id, name: str) -> str:
    if name == AUTO:
        store.cmd("DEL", KEY)
        tg.answer_callback(callback_id, "Đã chuyển về tự động")
        source = "theo GEMINI_MODELS" if cfg.gemini_models else "bản Flash mới nhất"
        tg.edit_text(message_id, f"✅ Từ giờ bot tự chọn model ({source}).")
        return "ok: model tự động"
    if not model_kind(name):
        tg.answer_callback(callback_id)
        return "ignored: tên model lạ"

    tg.answer_callback(callback_id, "Đang thử…")
    tg.edit_text(message_id, f"⏳ Đang thử {name}…")
    problem = try_model(cfg.gemini_key, name)
    if problem:
        tg.edit_text(message_id, f"⚠️ {name} chưa dùng được: {problem}.\nBot giữ model cũ. Gõ /model để chọn cái khác.")
        return f"failed: {name}: {problem}"
    store.cmd("SET", KEY, name)
    tg.edit_text(message_id, f"✅ Từ bài sau, {name} sẽ soạn bài.")
    return f"ok: chọn {name}"
