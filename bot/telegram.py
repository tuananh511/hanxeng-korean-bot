import time

import requests

MAX_ATTEMPTS = 3
MAX_RETRY_WAIT = 20  # giây; Telegram bắt chờ lâu hơn thì báo lỗi luôn


class TelegramError(RuntimeError):
    """Lỗi gọi Bot API. Không bao giờ chứa URL, vì URL có token của bot."""


class Telegram:
    def __init__(self, token: str, chat_id: str):
        self._base = f"https://api.telegram.org/bot{token}"
        self._chat_id = chat_id
        self._http = requests.Session()  # giữ kết nối khi gửi nhiều tin liên tiếp

    def _post(self, method: str, **kwargs):
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                r = self._http.post(f"{self._base}/{method}", timeout=30, **kwargs)
            except requests.RequestException as ex:
                raise TelegramError(f"{method}: {type(ex).__name__}") from None
            try:
                body = r.json()
            except ValueError:
                body = {}
            if r.status_code < 400:
                return body.get("result")
            # gửi dồn dập vào 1 chat (bài kiểm tra tổng) có thể bị 429: chờ đúng thời gian Telegram yêu cầu
            wait = (body.get("parameters") or {}).get("retry_after", 1)
            if r.status_code != 429 or attempt == MAX_ATTEMPTS or wait > MAX_RETRY_WAIT:
                raise TelegramError(f"{method}: HTTP {r.status_code} {body.get('description', '')}".strip())
            time.sleep(wait)

    @staticmethod
    def _keyboard(rows):
        """rows: [[(chữ trên nút, callback_data), ...], ...]"""
        return {
            "inline_keyboard": [
                [{"text": text, "callback_data": data} for text, data in row] for row in rows
            ]
        }

    def text(self, text: str, html: bool = False, rows=None):
        payload = {"chat_id": self._chat_id, "text": text}
        if html:
            payload["parse_mode"] = "HTML"
        if rows:
            payload["reply_markup"] = self._keyboard(rows)
        self._post("sendMessage", json=payload)

    def edit_text(self, message_id, text: str, rows=None):
        """Sửa tin nhắn (bỏ nút nếu không truyền rows). Chỉ là hiển thị nên lỗi thì bỏ qua."""
        payload = {"chat_id": self._chat_id, "message_id": message_id, "text": text}
        if rows:
            payload["reply_markup"] = self._keyboard(rows)
        try:
            self._post("editMessageText", json=payload)
        except TelegramError:
            pass

    def answer_callback(self, callback_id: str, text: str = ""):
        """Tắt vòng xoay trên nút. Chỉ là hiển thị nên lỗi thì bỏ qua."""
        try:
            self._post(
                "answerCallbackQuery",
                json={"callback_query_id": callback_id, "text": text},
            )
        except TelegramError:
            pass

    def set_commands(self, commands: dict[str, str]):
        """Đặt danh sách lệnh hiện ra khi gõ "/"."""
        self._post("setMyCommands", json={
            "commands": [{"command": name, "description": text} for name, text in commands.items()]})

    def voice(self, audio: bytes, caption: str):
        self._post(
            "sendVoice",
            data={"chat_id": self._chat_id, "caption": caption[:1000]},
            files={"voice": ("audio.mp3", audio, "audio/mpeg")},
        )

    def quiz(self, question: str, options: list[str], correct_index: int, explanation: str) -> str:
        """Trả về id của poll, để khớp với câu trả lời gửi về sau."""
        result = self._post(
            "sendPoll",
            json={
                "chat_id": self._chat_id,
                "question": question[:300],
                "options": [o[:100] for o in options],
                "type": "quiz",
                "correct_option_ids": [correct_index],  # Bot API >= 9.6
                "correct_option_id": correct_index,  # tên cũ, giữ để tương thích
                "explanation": explanation[:200],
                "is_anonymous": False,  # bắt buộc để nhận được poll_answer
            },
        )
        return result["poll"]["id"]
