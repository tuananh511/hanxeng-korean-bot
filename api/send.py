import hmac
import json
import sys
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bot.config import load_settings  # noqa: E402
from bot.daily import run_daily  # noqa: E402
from bot.webhook import handle_update  # noqa: E402


def _redact(cfg, msg: str) -> str:
    """Che mọi secret và định danh riêng để không lộ trong log hay phản hồi."""
    for secret in (
        cfg.telegram_token, cfg.gemini_key, cfg.redis_token, cfg.cron_secret, cfg.webhook_secret,
        urlparse(cfg.redis_url).hostname, cfg.chat_id,
    ):
        if secret:
            msg = msg.replace(secret, "***").replace(quote(secret, safe=""), "***")
    return msg


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def _log(msg: str) -> None:
    print(msg, file=sys.stderr, flush=True)


class handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        """Tắt log mặc định: nó in cả URL, tức là in cả ?key=<CRON_SECRET>."""

    def _reply(self, status: int, body: str):
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def _settings(self):
        """Đọc cấu hình; thiếu thì trả 500 chung chung, chi tiết chỉ nằm trong log."""
        try:
            return load_settings()
        except Exception as ex:
            _log(f"config error: {ex}")
            self._reply(500, "config error (xem log)")
            return None

    def _cron_key(self) -> str:
        """Ưu tiên header `Authorization: Bearer <CRON_SECRET>`; vẫn nhận ?key= cho job cũ."""
        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        if scheme.lower() == "bearer":
            return token.strip()
        return parse_qs(urlparse(self.path).query).get("key", [""])[0]

    # cron-job.org gọi mỗi sáng: GET /
    def do_GET(self):
        cfg = self._settings()
        if cfg is None:
            return
        if not _same(self._cron_key(), cfg.cron_secret):
            return self._reply(401, "unauthorized")

        try:
            status, result = 200, run_daily(cfg)
        except Exception as ex:
            status, result = 500, _redact(cfg, f"error: {ex}")
            _log(f"cron {result}")
        self._reply(status, result)

    # Telegram gọi khi bạn bấm nút: POST / (kèm header secret của webhook)
    def do_POST(self):
        cfg = self._settings()
        if cfg is None:
            return
        token = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not cfg.webhook_secret or not _same(token, cfg.webhook_secret):
            return self._reply(401, "unauthorized")

        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
            update = json.loads(self.rfile.read(length) or b"{}")
            result = handle_update(cfg, update)
        except Exception as ex:
            result = _redact(cfg, f"error: {ex}")
            _log(f"webhook {result}")
        # luôn trả 200 để Telegram không gửi lại cùng một cú bấm
        self._reply(200, result)
