"""Lệnh /model: chọn model Gemini MIỄN PHÍ ngay trong chat.

Google không có API nào nói model nào miễn phí. Bot loại các dòng trả phí đã biết (xem gemini._PAID); model nào khi soạn
bài mới lộ ra là không miễn phí hoặc đã bị gỡ thì ghi nhớ và ẩn. Không gọi thử lúc mở menu hay lúc chọn: tốn lượt, và
gói miễn phí hay quá tải nên gọi thử hỏng không có nghĩa là model không dùng được.

Lựa chọn nằm ở Redis và được ưu tiên hơn GEMINI_MODELS. Model đã chọn mà lỗi thì vẫn chuyển sang các model sau.
"""
from typing import Iterable

import requests

from .config import Settings
from .gemini import available_models
from .store import Store
from .telegram import Telegram

KEY = "gemini_model"
UNUSABLE = "unusable_models"
UNUSABLE_TTL = 7 * 86400   # sau một tuần cho hiện lại, phòng khi Google mở lại
AUTO = "auto"              # nút "Tự động": bỏ lựa chọn, quay về GEMINI_MODELS hoặc tự tìm
MAX_SHOWN = 8


def preferred(cfg: Settings, store: Store) -> tuple[str, ...]:
    """Thứ tự model để thử: bạn chọn bằng /model, rồi GEMINI_MODELS. Sau đó GeminiClient tự tìm thêm."""
    chosen = store.cmd("GET", KEY)
    return tuple(dict.fromkeys([*([chosen] if chosen else []), *cfg.gemini_models]))


def remember_unusable(store: Store, names: Iterable[str]) -> None:
    commands = [("SADD", UNUSABLE, name) for name in names]
    if commands:
        store.tx(*commands, ("EXPIRE", UNUSABLE, UNUSABLE_TTL))


def send_menu(cfg: Settings, store: Store, tg: Telegram) -> str:
    try:
        names = available_models(cfg.gemini_key)
    except requests.RequestException:
        tg.text("⚠️ Chưa lấy được danh sách model từ Google. Lát nữa gõ /model lại nhé.")
        return "failed: không có danh sách model"
    hidden = set(store.cmd("SMEMBERS", UNUSABLE) or [])
    names = [name for name in names if name not in hidden][:MAX_SHOWN]

    chosen = store.cmd("GET", KEY)
    if chosen:
        current = f"{chosen} (bạn chọn)"
        if chosen not in names:
            current += "\n⚠️ Model này không còn trong danh sách miễn phí, bạn nên chọn cái khác."
    elif cfg.gemini_models:
        current = f"{cfg.gemini_models[0]} (theo GEMINI_MODELS)"
    else:
        current = "tự động"
    rows = [[(("✅ " if name == chosen else "") + name, f"model:{name}")] for name in names]
    rows.append([(("" if chosen else "✅ ") + "🔄 Tự động", f"model:{AUTO}")])
    tg.text(
        f"🤖 Model soạn bài: {current}\n\n"
        "Các model miễn phí, mới nhất ở trên. Bản mới soạn hay hơn nhưng hay quá tải và ít lượt; "
        "bản flash-lite nhẹ hơn, ít bị nghẽn và nhiều lượt hơn.\n\n"
        "Model bạn chọn bị nghẽn thì bot tự dùng model khác để bạn vẫn có bài.",
        rows=rows,
    )
    return f"ok: menu {len(names)} model"


def choose(cfg: Settings, store: Store, tg: Telegram, callback_id: str, message_id, name: str) -> str:
    if name == AUTO:
        store.cmd("DEL", KEY)
        tg.answer_callback(callback_id, "Đã chuyển về tự động")
        source = "theo GEMINI_MODELS" if cfg.gemini_models else "bản Flash mới nhất"
        tg.edit_text(message_id, f"✅ Từ giờ bot tự chọn model ({source}).")
        return "ok: model tự động"
    if not name.startswith("gemini-"):
        tg.answer_callback(callback_id, "Nút này đã cũ, gõ /model lại nhé")
        return "ignored: tên model lạ"
    store.cmd("SET", KEY, name)
    tg.answer_callback(callback_id, "Đã chọn")
    tg.edit_text(message_id, f"✅ Đã chọn {name}. Gõ /hoc để thử ngay.")
    return f"ok: chọn {name}"
