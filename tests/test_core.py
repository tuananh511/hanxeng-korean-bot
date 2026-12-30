import dataclasses
import json
import random
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bot import daily, exam, lesson, review, webhook  # noqa: E402
from bot.config import Settings  # noqa: E402
from bot.gemini import GeminiClient, GeminiError, automatic_models  # noqa: E402
from bot.models import PRICING_URL, find, preferred  # noqa: E402
from bot.telegram import TelegramError  # noqa: E402
from fakes import FakeStore  # noqa: E402

TODAY = date(2026, 12, 5)
CHAT = "123"


def make_cfg(**over) -> Settings:
    base = Settings("t", CHAT, "cron", "hook", "g", ("m1",), "u", "rt", "L", "v", "")
    return dataclasses.replace(base, **over)


def _resp(status=200, payload=None):
    r = MagicMock()
    r.status_code = status
    r.json.return_value = payload or {}
    if status >= 400:
        r.raise_for_status.side_effect = requests.HTTPError(response=r)
    return r


def _model(name, methods=("generateContent",)):
    return {"name": f"models/{name}", "supportedGenerationMethods": list(methods)}


def _word(ko="물", vi="nước"):
    """Bài hợp lệ như Gemini trả về, có cụm, cụm thay từ và câu mới."""
    return {"ko": ko, "vi": vi, "form": ko, "phrase": f"{ko} 좀 주세요", "phrase_vi": f"Cho tôi {vi}", "tip": "tip",
            "swaps": [{"ko": "이거 좀 주세요", "vi": "Cho tôi cái này"}, {"ko": "빵 좀 주세요", "vi": "Cho tôi bánh mì"}],
            "new_ko": f"{ko} 있어요?", "new_vi": f"Có {vi} không?",
            "wrong_phrase_vi": ["Cho tôi lửa", "Cho tôi gió", "Cho tôi đất"],
            "wrong_new_vi": ["Có lửa không?", "Có gió không?", "Có đất không?"]}


def _old_word(ko="밥", vi="cơm"):
    """Dữ liệu bản trước 0.7: chỉ có từ rời."""
    return {"ko": ko, "rom": "bap", "vi": vi, "wrong_vi": ["lửa", "gió", "đất"]}


def _tap(data, chat=CHAT):
    return {"callback_query": {"id": "cb1", "data": data,
                               "message": {"message_id": 7, "chat": {"id": int(chat)}}}}


class GeminiTest(unittest.TestCase):
    def test_automatic_picks_latest_flash_then_latest_lite(self):
        models = {"models": [
            _model("gemini-2.5-flash"),
            _model("gemini-3.8-flash"),
            _model("gemini-3.9-flash-lite"),
            _model("gemini-4.0-flash-preview"),
            _model("gemini-3.10-flash", ("embedContent",)),
        ]}
        with patch("bot.gemini.requests.get", return_value=_resp(200, models)):
            self.assertEqual(automatic_models("k"), ["gemini-3.8-flash", "gemini-3.9-flash-lite"])

    def test_fallback_to_discovered_model_when_configured_fails(self):
        ok = {"candidates": [{"content": {"parts": [{"text": '{"ko": "물"}'}]}}]}

        def fake_post(url, **kw):
            return _resp(404) if "old-model" in url else _resp(200, ok)

        listing = {"models": [_model("gemini-9.9-flash")]}
        with patch("bot.gemini.requests.post", side_effect=fake_post), \
             patch("bot.gemini.requests.get", return_value=_resp(200, listing)):
            result, used = GeminiClient("k", ("old-model",)).generate_json("p", {}, lambda w: True)
        self.assertEqual(used, "gemini-9.9-flash")
        self.assertEqual(result["ko"], "물")


class FailureTest(unittest.TestCase):
    """Gói miễn phí hay hết lượt, quá tải hoặc treo: phải đổi model và nói rõ lý do."""

    def client(self, answers, models, listing=()):
        """answers: tên model → danh sách trả lời lần lượt (mã HTTP, (mã, nội dung) hoặc exception); hết thì lặp cái cuối."""
        ok = {"candidates": [{"content": {"parts": [{"text": json.dumps(_word())}]}}]}
        self.calls = []

        def fake_post(url, **kw):
            name = url.rsplit("/", 1)[1].split(":")[0]
            self.calls.append((name, kw["json"]["generationConfig"]))
            queue = answers[name]
            answer = queue.pop(0) if len(queue) > 1 else queue[0]
            if isinstance(answer, Exception):
                raise answer
            status, text = answer if isinstance(answer, tuple) else (answer, "")
            response = _resp(status, ok)
            response.text = text
            return response

        for p in (patch("bot.gemini.requests.post", side_effect=fake_post), patch("bot.gemini.time.sleep"),
                  patch("bot.gemini.requests.get",
                        return_value=_resp(200, {"models": [_model(n) for n in listing]})),
                  patch("bot.lesson.tts_many", side_effect=lambda items: [b"mp3"] * len(items))):
            p.start()
            self.addCleanup(p.stop)
        return GeminiClient("k", models)

    def names(self):
        return [name for name, _ in self.calls]

    def notice(self, answer):
        tg, models, store = MagicMock(), ("main", "backup"), FakeStore()
        lesson.start_lesson(make_cfg(gemini_models=models), store, tg,
                            self.client({"main": [answer], "backup": [200]}, models))
        return tg.text.call_args_list[0].args[0]

    def test_notice_gives_the_real_reason_and_advises_change_only_when_waiting_is_useless(self):
        for answer, reason, advise in (
            ((429, "limit: 20, model: x"), "hết lượt", False), ((429, "limit: 0, model: x"), "không có lượt", True),
            (503, "quá tải (503)", False), (404, "đã bị gỡ", True), (requests.ReadTimeout(), "không trả lời", False),
        ):
            with self.subTest(reason):
                text = self.notice(answer)
                self.assertIn(reason, text)
                self.assertIn("backup", text)
                self.assertEqual("/model" in text, advise)

    def test_overloaded_model_is_retried_once_then_flash_lite_takes_over(self):
        client = self.client({"gemini-helium": [503], "gemini-3.8-flash": [requests.ReadTimeout()],
                              "gemini-3.5-flash-lite": [200]}, ("gemini-helium",),
                             listing=("gemini-3.8-flash", "gemini-3.5-flash-lite"))
        self.assertEqual(client.generate_json("p", {}, lambda w: True)[1], "gemini-3.5-flash-lite")
        self.assertEqual(self.names(), ["gemini-helium"] * 2 + ["gemini-3.8-flash", "gemini-3.5-flash-lite"])

    def test_short_overload_does_not_change_model(self):
        client = self.client({"m1": [503, 200]}, ("m1",))
        self.assertEqual(client.generate_json("p", {}, lambda w: True)[1], "m1")

    def test_model_without_thinking_level_is_called_again_without_it(self):
        client = self.client({"m1": [400, 200]}, ("m1",))
        client.generate_json("p", {}, lambda w: True)
        self.assertEqual(["thinkingConfig" in config for _, config in self.calls], [True, False])

    def test_button_and_command_list_reasons_when_every_model_fails(self):
        gem = self.client({"m1": [(429, "limit: 20")], "m2": [503]}, ("m1", "m2"))
        command = {"update_id": 1, "message": {"text": "/hoc", "chat": {"id": int(CHAT)}}}
        for update, method in ((_tap(f"learn:{TODAY}"), "edit_text"), (command, "text")):
            tg = MagicMock()
            with patch("bot.util.today_vn", return_value=TODAY), self.assertRaises(GeminiError):
                webhook.handle_update(make_cfg(), update, FakeStore(), tg, gem)
            shown = " ".join(map(str, getattr(tg, method).call_args.args))
            for part in ("m1: hết lượt", "m2: Google đang quá tải", "/model"):
                self.assertIn(part, shown)
        self.assertIn("15:00", GeminiError({"a": "hết lượt miễn phí (429)"}).hint)


class ModelChoiceTest(unittest.TestCase):
    MODELS = ["gemini-helium", "gemini-4-hydrogen", "gemini-4-neon", "gemini-3.8-flash", "gemini-3.6-flash",
              "gemini-3-flash-preview", "gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemma-4-31b-it"]
    NOT_TEXT = ["gemini-3.8-flash-tts", "gemini-2.5-flash-image", "gemini-3.8-live", "gemini-omni-1.1-flash"]

    def setUp(self):
        self.store, self.tg, self.count = FakeStore(), MagicMock(), 0
        listing = {"models": [_model(n) for n in self.MODELS + self.NOT_TEXT]}
        for p in (patch("bot.gemini.requests.get", side_effect=lambda *a, **k: _resp(200, listing)),
                  patch("bot.gemini.requests.post", side_effect=AssertionError("chọn model không được tốn lượt gọi"))):
            p.start()
            self.addCleanup(p.stop)

    def say(self, text):
        self.count += 1
        update = {"update_id": self.count, "message": {"text": text, "chat": {"id": int(CHAT)}}}
        return webhook.handle_update(make_cfg(), update, self.store, self.tg)

    def tap(self, name):
        return webhook.handle_update(make_cfg(), _tap(f"model:{name}"), self.store, self.tg)

    def chosen(self):
        return self.store.cmd("GET", "gemini_model")

    def test_find_resolves_names_as_people_type_them(self):
        available = {n: n for n in self.MODELS} | {"gemini-3.8-flash": "Gemini 3.8 Flash"}
        for typed, expected in {
            "Gemini 3.5 Flash-Lite": "gemini-3.5-flash-lite", "gemini 3.5 flash lite": "gemini-3.5-flash-lite",
            "3,5 flash-lite": "gemini-3.5-flash-lite", "models/gemini-3.8-flash": "gemini-3.8-flash",
            "3.8 FLASH": "gemini-3.8-flash", "Helium": "gemini-helium", "Gemini 4 Hydrogen": "gemini-4-hydrogen",
            "hydrogen": "gemini-4-hydrogen", "Gemini 3 Flash": "gemini-3-flash-preview", "Gemma 4": "gemma-4-31b-it",
        }.items():
            with self.subTest(typed):
                self.assertEqual(find(typed, available), (expected, []))

    def test_find_asks_back_when_unsure_and_never_guesses_typos(self):
        available = {n: n for n in self.MODELS}
        self.assertEqual(find("flash lite", available), (None, ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"]))
        self.assertEqual(find("Gemini Heliun", available), (None, ["gemini-helium"]))
        for nonsense in ("xin chào bạn", "gemini 9.9 ultra max", "!!!", ""):
            with self.subTest(nonsense):
                self.assertEqual(find(nonsense, available), (None, []))

    def test_command_sends_link_then_next_message_is_the_name(self):
        self.assertEqual(self.say("Gemini Helium"), "ignored")  # chưa gõ /model thì chữ thường vẫn bị bỏ qua
        self.say("/model")
        text = self.tg.text.call_args.args[0]
        self.assertIn(PRICING_URL, text)
        self.assertIn("m1 (theo GEMINI_MODELS)", text)
        self.assertTrue(self.say("không có đâu").startswith("failed"))
        self.assertEqual(self.say("Gemini Helium"), "ok: chọn gemini-helium")
        self.assertEqual(self.chosen(), "gemini-helium")
        self.assertEqual(self.say("cảm ơn"), "ignored")  # chọn xong thì thôi chờ

    def test_name_can_follow_the_command(self):
        self.assertEqual(self.say("/model@topikbot gemini 3.5 flash lite"), "ok: chọn gemini-3.5-flash-lite")

    def test_ambiguous_name_offers_buttons(self):
        self.say("/model flash lite")
        rows = self.tg.text.call_args.kwargs["rows"]
        self.assertEqual([row[0][0] for row in rows], ["gemini-3.1-flash-lite", "gemini-3.5-flash-lite"])
        self.tap(rows[1][0][0])
        self.assertEqual(self.chosen(), "gemini-3.5-flash-lite")
        self.assertEqual(self.say("cảm ơn"), "ignored")

    def test_media_model_is_not_accepted(self):
        self.say("/model gemini-3.8-flash-tts")
        self.assertIsNone(self.chosen())

    def test_choice_is_used_first_and_auto_restores_config(self):
        self.say("/model helium")
        self.assertEqual(preferred(make_cfg(), self.store), ("gemini-helium", "m1"))
        self.tap("auto")
        self.assertEqual(preferred(make_cfg(), self.store), ("m1",))
        for old_button in ("scan", "../x"):
            self.assertTrue(self.tap(old_button).startswith("ignored"))

    def test_lesson_asks_chosen_model_first(self):
        self.say("/model 3.5 flash-lite")
        with patch.object(GeminiClient, "_call", return_value=_word()) as call, \
             patch("bot.lesson.tts_many", side_effect=lambda items: [b"mp3"] * len(items)):
            out = lesson.start_lesson(make_cfg(), self.store, self.tg)
        self.assertEqual(call.call_args.args[0], "gemini-3.5-flash-lite")
        self.assertIn("model: gemini-3.5-flash-lite", out)

    def test_list_failure_is_explained(self):
        with patch("bot.gemini.requests.get", side_effect=requests.ConnectionError):
            self.say("/model helium")
        self.assertIn("Chưa hỏi được", self.tg.text.call_args.args[0])


class CommandMenuTest(unittest.TestCase):
    def test_menu_is_registered_once_after_deploy_and_retried_after_failure(self):
        store, tg = FakeStore(), MagicMock()
        tg.set_commands.side_effect = [TelegramError("setMyCommands: HTTP 500"), None]
        for i in range(4):
            webhook.handle_update(make_cfg(), {"update_id": i, "message": {"text": "x", "chat": {"id": int(CHAT)}}}, store, tg)
        self.assertEqual(tg.set_commands.call_count, 2)
        self.assertIn("model", tg.set_commands.call_args.args[0])

    def test_morning_run_registers_menu_too(self):
        tg = MagicMock()
        daily.run_daily(make_cfg(), FakeStore(), tg)
        tg.set_commands.assert_called_once()


class ValidateTest(unittest.TestCase):
    def test_filters_wrong_answers(self):
        w = _word() | {"wrong_phrase_vi": ["cho tôi nước", "lửa", "", "gió", "đất"]}
        self.assertTrue(lesson.is_valid(w))
        self.assertEqual(w["wrong_phrase_vi"], ["lửa", "gió", "đất"])

    def test_rejects_missing_fields(self):
        self.assertFalse(lesson.is_valid({"ko": "물", "wrong_phrase_vi": ["a", "b", "c"]}))


class ChooseModeTest(unittest.TestCase):
    def test_nothing_to_review_means_learn(self):
        self.assertEqual(daily.choose_mode(0, random.Random(1)), daily.LEARN)

    def test_too_many_untested_forces_review(self):
        self.assertEqual(daily.choose_mode(review.REVIEW_MAX, random.Random(1)), daily.REVIEW)

    def test_in_between_is_random_but_deterministic_per_seed(self):
        modes = {daily.choose_mode(2, random.Random(s)) for s in range(30)}
        self.assertEqual(modes, {daily.LEARN, daily.REVIEW})
        self.assertEqual(daily.choose_mode(2, random.Random("2026-12-05")),
                         daily.choose_mode(2, random.Random("2026-12-05")))


class ChooseExamModeTest(unittest.TestCase):
    def test_never_exam_below_threshold(self):
        modes = {daily.choose_mode(2, random.Random(s), exam.EXAM_MIN - 1) for s in range(200)}
        self.assertNotIn(daily.EXAM, modes)

    def test_exam_is_random_once_enough_words_learned(self):
        modes = {daily.choose_mode(0, random.Random(s), exam.EXAM_MIN) for s in range(60)}
        self.assertEqual(modes, {daily.EXAM, daily.LEARN})
        self.assertEqual(daily.choose_mode(0, random.Random("2026-12-05"), exam.EXAM_MIN),
                         daily.choose_mode(0, random.Random("2026-12-05"), exam.EXAM_MIN))

    def test_exam_forced_when_too_many_words_without_exam(self):
        for s in range(30):
            self.assertEqual(daily.choose_mode(1, random.Random(s), daily.EXAM_FORCE), daily.EXAM)


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.store, self.tg = FakeStore(), MagicMock()
        self.gem = MagicMock()
        self.gem.generate_json.return_value = (_word(), "m1")
        fake_tts = lambda items: [b"mp3"] * len(items)  # noqa: E731
        for p in (patch("bot.util.today_vn", return_value=TODAY),
                  patch("bot.lesson.tts_many", side_effect=fake_tts),
                  patch("bot.review.tts_many", side_effect=fake_tts)):
            p.start()
            self.addCleanup(p.stop)

    def _learn_via_button(self):
        return webhook.handle_update(make_cfg(), _tap(f"learn:{TODAY}"), self.store, self.tg, self.gem)

    def test_first_run_sends_invite_with_buttons_and_is_idempotent(self):
        out = daily.run_daily(make_cfg(), self.store, self.tg)
        self.assertTrue(out.startswith("ok"))
        rows = self.tg.text.call_args.kwargs["rows"]
        self.assertEqual(rows[0][0][1], f"learn:{TODAY}")
        self.tg.quiz.assert_not_called()
        self.assertTrue(daily.run_daily(make_cfg(), self.store, self.tg).startswith("skip"))
        self.assertEqual(self.tg.text.call_count, 1)

    def test_tap_learn_sends_lesson_without_quiz_and_queues_word(self):
        out = self._learn_via_button()
        self.assertTrue(out.startswith("ok: học cụm #1"))
        self.assertEqual(self.tg.voice.call_count, 2)
        self.tg.quiz.assert_not_called()
        self.assertEqual(self.store.lists["ko_untested"], ["물"])
        self.assertIsNotNone(self.store.cmd("HGET", "words", "물"))

    def test_double_tap_sends_only_one_lesson(self):
        self._learn_via_button()
        self.assertEqual(self._learn_via_button(), "duplicate")
        self.assertEqual(self.gem.generate_json.call_count, 1)

    def test_failed_lesson_releases_lock_so_user_can_retry(self):
        self.gem.generate_json.side_effect = [RuntimeError("boom"), (_word(), "m1")]
        with self.assertRaises(RuntimeError):
            self._learn_via_button()
        self.assertTrue(self._learn_via_button().startswith("ok"))

    def test_skip_button_sends_nothing(self):
        out = webhook.handle_update(make_cfg(), _tap(f"skip:{TODAY}"), self.store, self.tg, self.gem)
        self.assertEqual(out, "skipped")
        self.gem.generate_json.assert_not_called()

    def test_stale_button_expires(self):
        out = webhook.handle_update(make_cfg(), _tap("learn:2026-12-04"), self.store, self.tg, self.gem)
        self.assertEqual(out, "expired")
        self.gem.generate_json.assert_not_called()

    def test_tap_from_other_chat_is_ignored(self):
        out = webhook.handle_update(make_cfg(), _tap(f"learn:{TODAY}", chat="999"),
                                    self.store, self.tg, self.gem)
        self.assertTrue(out.startswith("ignored"))
        self.gem.generate_json.assert_not_called()

    def test_review_quizzes_words_since_last_test_then_clears_queue(self):
        for ko, vi in (("물", "nước"), ("밥", "cơm")):
            self.gem.generate_json.return_value = (_word(ko, vi), "m1")
            self.store.kv.pop(f"lesson:{TODAY}", None)
            self._learn_via_button()
        self.assertEqual(self.store.lists["ko_untested"], ["물", "밥"])

        out = daily.run_daily(make_cfg(force_mode="review"), self.store, self.tg)
        self.assertEqual(out, "ok: kiểm tra nhanh 2 từ")
        self.assertEqual(self.tg.quiz.call_count, 2)
        self.assertEqual(self.store.lists["ko_untested"], [])

    def test_review_mode_with_empty_queue_falls_back_to_invite(self):
        out = daily.run_daily(make_cfg(force_mode="review"), self.store, self.tg)
        self.assertIn("lời mời", out)
        self.tg.quiz.assert_not_called()

    # ---- kiểm tra tổng ----
    def _seed_words(self, n, untested=0):
        for i in range(n):
            ko = f"w{i}"
            self.store.sets.setdefault("ko_seen", set()).add(ko)
            self.store.hashes.setdefault("words", {})[ko] = (
                '{"ko": "%s", "rom": "r%d", "vi": "nghia%d", "wrong_vi": ["a", "b", "c"]}' % (ko, i, i))
        self.store.lists["ko_untested"] = [f"w{i}" for i in range(n - untested, n)]

    def test_exam_invite_sent_when_forced_and_enough_words(self):
        self._seed_words(daily.EXAM_FORCE)
        out = daily.run_daily(make_cfg(), self.store, self.tg)
        self.assertIn("kiểm tra tổng", out)
        rows = self.tg.text.call_args.kwargs["rows"]
        self.assertEqual(rows[0][0][1], f"exam:{TODAY}")
        self.tg.quiz.assert_not_called()  # bài chỉ gửi khi bấm nút

    def test_force_exam_with_no_words_falls_back_to_learn_invite(self):
        out = daily.run_daily(make_cfg(force_mode="exam"), self.store, self.tg)
        self.assertIn("lời mời học", out)

    def test_tap_exam_sends_sample_of_all_words_and_resets_counter(self):
        self._seed_words(25, untested=3)
        out = webhook.handle_update(make_cfg(), _tap(f"exam:{TODAY}"), self.store, self.tg, self.gem)
        self.assertEqual(out, "ok: kiểm tra tổng 10/25 từ")
        self.assertEqual(self.tg.quiz.call_count, exam.EXAM_QUESTIONS)
        self.assertEqual(self.tg.voice.call_count, exam.EXAM_QUESTIONS)
        asked = {c.args[3].split(" [")[0] for c in self.tg.quiz.call_args_list}  # explanation bắt đầu bằng từ Hàn
        self.assertEqual(len(asked), exam.EXAM_QUESTIONS)  # không hỏi trùng
        self.assertEqual(self.store.cmd("GET", "exam_base"), "25")
        self.assertEqual(exam.learned_since_exam(self.store), 0)
        # từ đã được kiểm tra tổng thì rời hàng chờ kiểm tra nhanh
        self.assertFalse(asked & set(self.store.lists["ko_untested"]))

    def test_double_tap_exam_sends_only_one_exam(self):
        self._seed_words(12)
        webhook.handle_update(make_cfg(), _tap(f"exam:{TODAY}"), self.store, self.tg, self.gem)
        out = webhook.handle_update(make_cfg(), _tap(f"exam:{TODAY}"), self.store, self.tg, self.gem)
        self.assertEqual(out, "duplicate")
        self.assertEqual(self.tg.quiz.call_count, 10)

    def test_failed_exam_releases_lock_and_keeps_counter(self):
        self._seed_words(12)
        self.tg.quiz.side_effect = [RuntimeError("boom")]
        with self.assertRaises(RuntimeError):
            webhook.handle_update(make_cfg(), _tap(f"exam:{TODAY}"), self.store, self.tg, self.gem)
        self.assertIsNone(self.store.cmd("GET", "exam_base"))
        self.tg.quiz.side_effect = None
        out = webhook.handle_update(make_cfg(), _tap(f"exam:{TODAY}"), self.store, self.tg, self.gem)
        self.assertTrue(out.startswith("ok: kiểm tra tổng"))

    def test_exam_with_no_words_says_so_and_releases_lock(self):
        out = webhook.handle_update(make_cfg(), _tap(f"exam:{TODAY}"), self.store, self.tg, self.gem)
        self.assertEqual(out, "empty")
        self.assertNotIn(f"exam:{TODAY}", self.store.kv)

    def test_stale_exam_button_expires(self):
        out = webhook.handle_update(make_cfg(), _tap("exam:2026-12-04"), self.store, self.tg, self.gem)
        self.assertEqual(out, "expired")
        self.tg.quiz.assert_not_called()

    def test_exam_counter_counts_only_words_learned_after_last_exam(self):
        self._seed_words(12)
        self.assertEqual(exam.learned_since_exam(self.store), 12)
        self.store.cmd("SET", "exam_base", "12")
        self.assertEqual(exam.learned_since_exam(self.store), 0)
        self.store.sets["ko_seen"].add("new")
        self.assertEqual(exam.learned_since_exam(self.store), 1)


if __name__ == "__main__":
    unittest.main()
