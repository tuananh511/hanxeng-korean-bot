"""Mô phỏng nhiều tuần dùng bot: HTTP endpoint thật, Redis thật, Telegram giả; bỏ qua Gemini và TTS.

    uv run --with redis python tools/simulate.py [số ngày, mặc định 84]

Cần có lệnh redis-server. Dùng một Redis tạm ở cổng riêng, không đụng dữ liệu thật hay mạng ngoài.
"""
import json
import os
import random
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import redis
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from api import send  # noqa: E402
from bot import gemini, telegram, util  # noqa: E402

REDIS_PORT = 6399
CHAT = 5
db = redis.Redis(port=REDIS_PORT, decode_responses=True)
sent, polls = [], []


class Upstream(BaseHTTPRequestHandler):
    """Đóng vai Upstash REST (chuyển lệnh sang Redis thật) và Telegram Bot API."""

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        if self.path == "/redis":
            reply = {"result": self._redis(json.loads(body))}
        elif self.path == "/redis/multi-exec":
            reply = [{"result": self._redis(c)} for c in json.loads(body)]
        else:
            reply = {"ok": True, "result": self._telegram(self.path.rsplit("/", 1)[1], body)}
        data = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    @staticmethod
    def _redis(command):
        value = db.execute_command(*command)
        return "OK" if value is True else list(value) if isinstance(value, set) else value

    @staticmethod
    def _telegram(method, body):
        payload = json.loads(body) if method != "sendVoice" else None
        sent.append((method, payload))
        if method != "sendPoll":
            return {}
        poll_id = f"poll{len(sent)}"
        polls.append((poll_id, payload["correct_option_ids"][0], len(payload["options"])))
        return {"poll": {"id": poll_id}}


def serve(server):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"


def main(days: int) -> None:
    upstream = serve(ThreadingHTTPServer(("127.0.0.1", 0), Upstream))
    bot_url = serve(HTTPServer(("127.0.0.1", 0), send.handler)) + "/"
    env = {
        "TELEGRAM_BOT_TOKEN": "1:fake", "TELEGRAM_CHAT_ID": str(CHAT), "CRON_SECRET": "cron",
        "WEBHOOK_SECRET": "hook", "GEMINI_API_KEY": "fake", "GEMINI_MODELS": "fake", "FORCE_MODE": "",
        "UPSTASH_REDIS_REST_URL": f"{upstream}/redis", "UPSTASH_REDIS_REST_TOKEN": "fake", "NO_PROXY": "127.0.0.1",
        "no_proxy": "127.0.0.1",
    }
    today = [date(2027, 1, 4)]
    rng = random.Random(1)
    counter = iter(range(1, 10**6))

    def fake_gemini(self, model, prompt, schema):
        n = next(counter)
        ko = "단" + chr(0xAC00 + n % 11172)  # từ giả, mỗi lần một từ khác
        return {"ko": ko, "vi": f"nghĩa {n}", "form": ko, "phrase": f"{ko} 좀 주세요", "phrase_vi": f"cụm {n}", "tip": "t",
                "swaps": [{"ko": "이거 좀 주세요", "vi": "cái này"}, {"ko": "빵 좀 주세요", "vi": "bánh mì"}],
                "new_ko": f"{ko} 있어요?", "new_vi": f"câu {n}",
                "wrong_phrase_vi": ["a", "b", "c"], "wrong_new_vi": ["d", "e", "f"]}

    original_init = telegram.Telegram.__init__

    def fake_init(self, token, chat_id):
        original_init(self, token, chat_id)
        self._base = f"{upstream}/bot"

    def cron():
        return requests.get(bot_url, headers={"Authorization": "Bearer cron"}, timeout=30).text

    def push(update):
        return requests.post(bot_url, json={"update_id": next(counter), **update}, timeout=30,
                             headers={"X-Telegram-Bot-Api-Secret-Token": "hook"}).text

    def tap(action):
        return push({"callback_query": {"id": "1", "data": f"{action}:{today[0]}",
                                        "message": {"message_id": 1, "chat": {"id": CHAT}}}})

    def expect(result, prefix):
        if not result.startswith(prefix):
            raise SystemExit(f"{today[0]}: cần '{prefix}', nhận '{result}'")
        return result

    def fake_tts(items):
        return [b"mp3"] * len(items)

    modes = Counter()
    random.seed(1)
    with patch.dict(os.environ, env), patch.object(util, "today_vn", lambda: today[0]), \
         patch.object(gemini.GeminiClient, "_call", fake_gemini), \
         patch.object(telegram.Telegram, "__init__", fake_init), \
         patch("bot.lesson.tts_many", fake_tts), patch("bot.review.tts_many", fake_tts), \
         patch("bot.recap.tts_many", fake_tts):
        for ko in "물밥집":  # vài từ rời như dữ liệu trước bản 0.7, để thử việc nâng thành cụm
            db.sadd("ko_seen", ko)
            db.rpush("ko_untested", ko)
            db.hset("words", ko, json.dumps({"ko": ko, "rom": "r", "vi": f"nghĩa {ko}", "wrong_vi": ["a", "b", "c"]}))
        for _ in range(days):
            result = expect(cron(), "ok")
            expect(cron(), "skip")  # job dự phòng không gửi lại
            mode = next((m for text, m in (("ôn tuần", "recap"), ("kiểm tra tổng", "exam"), ("nhanh", "review"))
                         if text in result), "learn")
            modes[mode] += 1
            if mode != "review":
                expect(tap(mode), "ok")
                expect(tap(mode), "duplicate")
            for poll_id, correct, size in polls:
                choice = correct if rng.random() < 0.8 else (correct + 1) % size
                expect(push({"poll_answer": {"poll_id": poll_id, "option_ids": [choice],
                                             "user": {"id": CHAT}}}), "ok")
            polls.clear()
            today[0] += timedelta(days=1)
        expect(push({"message": {"text": "/hoc", "chat": {"id": CHAT}}}), "ok")
        left = [w for w in map(json.loads, db.hvals("words")) if "phrase" not in w]
        if left:
            raise SystemExit(f"còn {len(left)} từ cũ chưa thành cụm")
        expect(push({"message": {"text": "/tiendo", "chat": {"id": CHAT}}}), "ok")

    print(f"{days} ngày: {dict(modes)}\n\n{sent[-1][1]['text']}")


if __name__ == "__main__":
    if not shutil.which("redis-server"):
        sys.exit("Cần cài redis-server (Windows: chạy trong WSL).")
    process = subprocess.Popen(["redis-server", "--port", str(REDIS_PORT), "--save", ""], stdout=subprocess.DEVNULL)
    try:
        time.sleep(1)
        if process.poll() is not None:
            sys.exit(f"redis-server không chạy được, có thể cổng {REDIS_PORT} đang bận.")
        main(int(sys.argv[1]) if len(sys.argv) > 1 else 84)
    finally:
        process.terminate()
