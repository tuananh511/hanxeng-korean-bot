"""Test lớp hạ tầng: HTTP endpoint, Telegram, Upstash, khóa, và việc không để lộ secret."""
import contextlib
import io
import json
import os
import sys
import threading
import unittest
from http.server import HTTPServer
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from api import send  # noqa: E402
from bot import daily, lesson, store as store_mod  # noqa: E402
from bot.store import Store  # noqa: E402
from bot.telegram import Telegram, TelegramError  # noqa: E402
from fakes import FakeStore  # noqa: E402

ENV = {
    "TELEGRAM_BOT_TOKEN": "111:fake-bot-token", "TELEGRAM_CHAT_ID": "123",
    "CRON_SECRET": "fake-cron", "WEBHOOK_SECRET": "fake-hook", "GEMINI_API_KEY": "fake-gemini",
    "UPSTASH_REDIS_REST_URL": "https://fake-db.invalid", "UPSTASH_REDIS_REST_TOKEN": "fake-redis",
}


def _resp(status=200, payload=None):
    r = MagicMock(status_code=status)
    r.json.return_value = {} if payload is None else payload
    return r


class ApiTest(unittest.TestCase):
    def setUp(self):
        self.log = io.StringIO()
        for cm in (patch.dict(os.environ, ENV, clear=True), contextlib.redirect_stderr(self.log)):
            cm.__enter__()
            self.addCleanup(cm.__exit__, None, None, None)
        server = HTTPServer(("127.0.0.1", 0), send.handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.http = requests.Session()
        self.http.trust_env = False
        self.addCleanup(self.http.close)
        self.url = f"http://127.0.0.1:{server.server_port}/"

    def _get(self, path="", **headers):
        return self.http.get(self.url + path, headers=headers, timeout=5)

    def test_cron_requires_secret(self):
        with patch.object(send, "run_daily") as run:
            self.assertEqual(self._get().status_code, 401)
            self.assertEqual(self._get("?key=sai").status_code, 401)
            self.assertEqual(self._get(Authorization="Bearer sai").status_code, 401)
            run.assert_not_called()

    def test_cron_accepts_header_and_legacy_query_without_logging_the_key(self):
        with patch.object(send, "run_daily", return_value="ok: xin chào"):
            self.assertEqual(self._get(Authorization="Bearer fake-cron").content.decode(), "ok: xin chào")
            self.assertEqual(self._get("?key=fake-cron").status_code, 200)
        self.assertNotIn("fake-cron", self.log.getvalue())

    def test_errors_never_expose_secrets(self):
        leak = " ".join(ENV.values()) + " 111%3Afake-bot-token"
        with patch.object(send, "run_daily", side_effect=RuntimeError(leak)):
            r = self._get(Authorization="Bearer fake-cron")
        self.assertEqual(r.status_code, 500)
        for text in (r.text, self.log.getvalue()):
            self.assertIn("***", text)
            for secret in ("fake-", "123"):
                self.assertNotIn(secret, text)

    def test_config_error_is_generic_to_strangers(self):
        del os.environ["GEMINI_API_KEY"]
        r = self._get()
        self.assertEqual(r.status_code, 500)
        self.assertNotIn("GEMINI", r.text)
        self.assertIn("GEMINI_API_KEY", self.log.getvalue())

    def test_webhook_auth_and_always_200(self):
        def post(token, body=b"{}"):
            return self.http.post(
                self.url, data=body, headers={"X-Telegram-Bot-Api-Secret-Token": token}, timeout=5)

        with patch.object(send, "handle_update", return_value="ignored") as handle:
            self.assertEqual(post("sai").status_code, 401)
            handle.assert_not_called()
            self.assertEqual(post("fake-hook").text, "ignored")
            self.assertEqual(post("fake-hook", b"khong phai json").status_code, 200)

    def test_webhook_rejects_everything_when_secret_not_configured(self):
        os.environ["WEBHOOK_SECRET"] = ""
        self.assertEqual(self.http.post(self.url, data=b"{}", timeout=5).status_code, 401)


class TelegramTest(unittest.TestCase):
    def setUp(self):
        self.tg = Telegram("111:fake-bot-token", "123")
        self.tg._http = MagicMock()

    def test_waits_and_retries_when_rate_limited(self):
        self.tg._http.post.side_effect = [_resp(429, {"parameters": {"retry_after": 3}}), _resp()]
        with patch("bot.telegram.time.sleep") as sleep:
            self.tg.text("hi")
        sleep.assert_called_once_with(3)
        self.assertEqual(self.tg._http.post.call_count, 2)

    def test_gives_up_when_wait_is_too_long(self):
        self.tg._http.post.return_value = _resp(429, {"parameters": {"retry_after": 600}})
        with patch("bot.telegram.time.sleep") as sleep, self.assertRaises(TelegramError):
            self.tg.text("hi")
        sleep.assert_not_called()

    def test_network_error_does_not_contain_token(self):
        self.tg._http.post.side_effect = requests.ConnectionError("https://api.telegram.org/bot111:fake-bot-token/x")
        with self.assertRaises(TelegramError) as caught:
            self.tg.text("hi")
        self.assertNotIn("fake-bot-token", str(caught.exception))
        self.tg.edit_text(1, "chỉ là hiển thị")  # không ném lỗi
        self.tg.answer_callback("cb")

    def test_quiz_sends_new_and_legacy_answer_field(self):
        self.tg._http.post.return_value = _resp(200, {"ok": True, "result": {"poll": {"id": "p9"}}})
        self.assertEqual(self.tg.quiz("?", ["a", "b", "c"], 2, "giải thích"), "p9")
        payload = self.tg._http.post.call_args.kwargs["json"]
        self.assertEqual((payload["correct_option_ids"], payload["correct_option_id"]), ([2], 2))


class StoreTest(unittest.TestCase):
    def test_tx_posts_all_commands_in_one_request(self):
        s = Store("https://fake-db.invalid/", "t")
        s._http.post = MagicMock(return_value=_resp(200, [{"result": "OK"}, {"result": 1}]))
        self.assertEqual(s.tx(("SET", "a", "1"), ("SADD", "b", "x")), ["OK", 1])
        s._http.post.assert_called_once()
        self.assertEqual(s._http.post.call_args.args[0], "https://fake-db.invalid/multi-exec")

    def test_tx_raises_on_command_or_transaction_error(self):
        s = Store("https://fake-db.invalid", "t")
        for reply in ([{"result": "OK"}, {"error": "ERR x"}], {"error": "ERR y"}):
            s._http.post = MagicMock(return_value=_resp(200, reply))
            with self.assertRaises(RuntimeError):
                s.tx(("SET", "a", "1"))

    def test_running_lock_is_short_and_finished_lock_is_long(self):
        s = MagicMock()
        store_mod.acquire(s, "k")
        self.assertEqual(s.cmd.call_args.args, ("SET", "k", "running", "NX", "EX", store_mod.LOCK_TTL))
        store_mod.finish(s, "k")
        self.assertEqual(s.cmd.call_args.args[-1], store_mod.DONE_TTL)

    def test_failed_morning_run_can_be_retried_by_backup_job(self):
        fake, tg = FakeStore(), MagicMock()
        cfg = MagicMock(force_mode="learn")
        tg.text.side_effect = [TelegramError("sendMessage: HTTP 500"), None]
        with self.assertRaises(TelegramError):
            daily.run_daily(cfg, fake, tg)
        self.assertTrue(daily.run_daily(cfg, fake, tg).startswith("ok"))
        self.assertTrue(daily.run_daily(cfg, fake, tg).startswith("skip"))


class LessonCleaningTest(unittest.TestCase):
    def _word(self, **over):
        return {"ko": "물", "rom": "mul", "vi": "nước", "ex_ko": "a", "ex_vi": "b", "tip": "t",
                "wrong_vi": ["lửa", "gió", "đất"], **over}

    def test_normalizes_whitespace_and_decomposed_hangul(self):
        w = self._word(ko=" \u1106\u116e\u11af ", tip="dòng 1\n\ndòng 2")
        self.assertTrue(lesson.is_valid(w))
        self.assertEqual((w["ko"], w["tip"]), ("물", "dòng 1 dòng 2"))

    def test_rejects_ambiguous_options_and_non_object(self):
        self.assertFalse(lesson.is_valid(self._word(wrong_vi=["Nước ", "lửa", "Lửa"])))
        self.assertFalse(lesson.is_valid(json.loads("[]")))


if __name__ == "__main__":
    unittest.main()
