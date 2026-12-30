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
from bot.gemini import GeminiClient, OutOfQuota, discover_latest_flash  # noqa: E402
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
    def test_discover_picks_highest_plain_flash(self):
        models = {"models": [
            _model("gemini-2.5-flash"),
            _model("gemini-3.8-flash"),
            _model("gemini-3.9-flash-lite"),
            _model("gemini-4.0-flash-preview"),
            _model("gemini-3.10-flash", ("embedContent",)),
        ]}
        with patch("bot.gemini.requests.get", return_value=_resp(200, models)):
            self.assertEqual(discover_latest_flash("k"), "gemini-3.8-flash")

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


class QuotaTest(unittest.TestCase):
    def client(self, statuses, models):
        ok = {"candidates": [{"content": {"parts": [{"text": json.dumps(_word())}]}}]}

        def fake_post(url, **kw):
            status = next(s for name, s in statuses.items() if name in url)
            return _resp(status, ok)

        for p in (patch("bot.gemini.requests.post", side_effect=fake_post),
                  patch("bot.gemini.requests.get", return_value=_resp(200, {"models": []})),
                  patch("bot.lesson.tts_many", side_effect=lambda items: [b"mp3"] * len(items))):
            p.start()
            self.addCleanup(p.stop)
        return GeminiClient("k", models)

    def notice(self, status):
        tg, models = MagicMock(), ("main", "backup")
        lesson.start_lesson(make_cfg(gemini_models=models), FakeStore(), tg,
                            self.client({"main": status, "backup": 200}, models))
        return tg.text.call_args_list[0].args[0]

    def test_notice_tells_quota_apart_from_broken_model(self):
        self.assertIn("hết lượt", self.notice(429))
        self.assertIn("đã bị gỡ", self.notice(404))

    def test_button_and_command_say_when_all_models_are_out_of_quota(self):
        gem = self.client({"m1": 429}, ("m1",))
        command = {"update_id": 1, "message": {"text": "/hoc", "chat": {"id": int(CHAT)}}}
        for update, method in ((_tap(f"learn:{TODAY}"), "edit_text"), (command, "text")):
            tg = MagicMock()
            with patch("bot.util.today_vn", return_value=TODAY), self.assertRaises(OutOfQuota):
                webhook.handle_update(make_cfg(), update, FakeStore(), tg, gem)
            self.assertIn(OutOfQuota.HINT, getattr(tg, method).call_args.args)

    def test_mixed_errors_are_not_reported_as_quota(self):
        with self.assertRaises(RuntimeError) as caught:
            self.client({"main": 429, "backup": 500}, ("main", "backup")).generate_json("p", {}, lambda w: True)
        self.assertNotIsInstance(caught.exception, OutOfQuota)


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
