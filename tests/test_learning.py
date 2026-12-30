"""Test lặp lại ngắt quãng, lệnh trong chat và ôn cuối tuần."""
import random
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bot import commands, daily, recap, review, srs, tts, webhook  # noqa: E402
from fakes import FakeStore  # noqa: E402
from test_core import CHAT, _tap, _word, make_cfg  # noqa: E402

SAT = date(2026, 12, 5)
SUN = date(2026, 12, 6)


class Base(unittest.TestCase):
    def setUp(self):
        self.today = SAT
        self.store, self.tg, self.gem = FakeStore(), MagicMock(), MagicMock()
        self.tg.quiz.side_effect = (f"p{i}" for i in range(1000))
        self.gem.generate_json.side_effect = ((_word(f"단어{i}", f"nghĩa{i}"), "m1") for i in range(1000))
        self.spoken = []

        def fake_tts(items):
            self.spoken.append(items)
            return [text.encode() for text, *_ in items]

        for p in (patch("bot.util.today_vn", side_effect=lambda: self.today),
                  *(patch(f"bot.{m}.tts_many", side_effect=fake_tts) for m in ("lesson", "review", "recap"))):
            p.start()
            self.addCleanup(p.stop)

    def handle(self, update):
        return webhook.handle_update(make_cfg(), update, self.store, self.tg, self.gem)

    def say(self, text, update_id=1, chat=CHAT):
        return self.handle({"update_id": update_id, "message": {"text": text, "chat": {"id": int(chat)}}})

    def answer(self, poll_id, options, user=CHAT):
        return self.handle({"poll_answer": {"poll_id": poll_id, "option_ids": options, "user": {"id": int(user)}}})

    def learn(self, n):
        for i in range(n):
            self.store.kv.pop(f"extra:{self.today}", None)
            self.assertTrue(self.say("/hoc", update_id=f"L{self.today}{i}").startswith("ok"))

    def ask(self, ko, correct=1):
        srs.remember_poll(self.store, f"q-{ko}", ko, correct, self.today)
        return f"q-{ko}"


class SrsTest(Base):
    def due_in(self, ko):
        return self.store.zsets["ko_due"][ko] - self.today.toordinal()

    def test_right_answers_space_out_and_wrong_answer_resets(self):
        waits = []
        for _ in range(7):
            self.answer(self.ask("물"), [1])
            waits.append(self.due_in("물"))
        self.assertEqual(waits, [3, 7, 14, 30, 60, 60, 60])
        self.answer(self.ask("물"), [0])
        # GT giữ hạn cũ khi hỏi, nhưng trả lời sai phải kéo hạn về ngày mai
        self.assertEqual(self.due_in("물"), 1)

    def test_same_answer_delivered_twice_counts_once(self):
        poll = self.ask("물")
        self.answer(poll, [1])
        self.assertTrue(self.answer(poll, [1]).startswith("ignored"))
        self.assertEqual(self.store.kv["stat_right"], "1")

    def test_ignores_strangers_unknown_polls_and_retracted_votes(self):
        poll = self.ask("물")
        self.assertTrue(self.answer(poll, [1], user="999").startswith("ignored"))
        self.assertTrue(self.answer("la", [1]).startswith("ignored"))
        self.assertTrue(self.answer(poll, []).startswith("ignored"))
        self.assertNotIn("ko_box", self.store.hashes)

    def test_unanswered_poll_comes_back_but_never_pulls_known_word_earlier(self):
        self.ask("물")
        self.assertEqual(self.due_in("물"), srs.NO_ANSWER_DAYS)
        self.store.zsets["ko_due"]["밥"] = self.today.toordinal() + 30
        self.ask("밥")
        self.assertEqual(self.due_in("밥"), 30)

    def test_poll_index_matches_the_word_that_was_asked(self):
        self.learn(3)
        review.send_review(make_cfg(), self.store, self.tg, self.today)
        for i, call in enumerate(self.tg.quiz.call_args_list):
            _, options, correct, explanation = call.args
            self.assertTrue(explanation.endswith(f"= {options[correct]}"))
            self.assertTrue(self.answer(f"p{i}", [correct]).startswith("ok: đúng"))

    def test_review_mixes_weakest_due_words_with_new_ones(self):
        self.learn(5)
        for i, box in ((2, 3), (3, 0), (4, 1)):
            ko = f"단어{i}"
            self.store.cmd("LREM", "ko_untested", 0, ko)
            self.store.cmd("ZADD", "ko_due", self.today.toordinal(), ko)
            self.store.cmd("HSET", "ko_box", ko, box)
        self.assertEqual(review.pick_words(self.store, self.today), ["단어0", "단어1", "단어3", "단어4"])

    def test_due_words_trigger_review_even_without_new_words(self):
        modes = {daily.choose_mode(0, random.Random(s), 0, 3) for s in range(40)}
        self.assertEqual(modes, {daily.LEARN, daily.REVIEW})
        self.assertEqual(daily.choose_mode(0, random.Random(1), 0, daily.REVIEW_FORCE), daily.REVIEW)


class CommandTest(Base):
    def test_hoc_teaches_and_telegram_retry_is_ignored(self):
        self.assertTrue(self.say("/hoc", 7).startswith("ok: học cụm #1"))
        self.assertEqual(self.say("/hoc", 7), "duplicate")
        self.assertEqual(self.gem.generate_json.call_count, 1)

    def test_hoc_daily_limit(self):
        for i in range(commands.EXTRA_MAX):
            self.say("/hoc", i)
        self.assertEqual(self.say("/hoc", 99), "limit")

    def test_failed_hoc_does_not_use_up_quota_and_can_retry(self):
        self.gem.generate_json.side_effect = [RuntimeError("boom"), (_word(), "m1")]
        with self.assertRaises(RuntimeError):
            self.say("/hoc", 1)
        self.assertIsNone(self.store.cmd("GET", f"extra:{SAT}"))
        self.assertTrue(self.say("/hoc", 2).startswith("ok"))

    def test_other_chat_and_plain_text_are_ignored(self):
        self.assertTrue(self.say("/hoc", chat="999").startswith("ignored"))
        self.assertEqual(self.say("xin chào"), "ignored")
        self.assertTrue(self.handle({"message": {"chat": {"id": int(CHAT)}, "photo": []}}).startswith("ignored"))
        self.tg.text.assert_not_called()

    def test_tiendo(self):
        self.say("/tiendo", 1)
        self.assertIn("chưa học từ nào", self.tg.text.call_args.args[0])
        self.learn(3)
        self.answer(self.ask("단어0"), [1])
        self.answer(self.ask("단어1"), [0])
        self.say("/TienDo@hanxeng_bot", 2)
        text = self.tg.text.call_args.args[0]
        for part in ("Đã học: 3 từ", "1/2 (50%)", "còn 7 từ", "단어1"):
            self.assertIn(part, text)
        self.assertNotIn("단어0", text)


class RecapTest(Base):
    def test_sunday_invites_recap_only_with_enough_words(self):
        self.learn(recap.RECAP_MIN - 1)
        self.today = SUN
        self.assertNotIn("ôn tuần", daily.run_daily(make_cfg(), self.store, self.tg))
        self.store.kv.clear()
        self.learn(1)
        self.assertIn("ôn tuần (3 từ)", daily.run_daily(make_cfg(), self.store, self.tg))
        self.assertEqual(self.tg.text.call_args.kwargs["rows"][0][0][1], f"recap:{SUN}")

    def test_recap_plays_korean_vietnamese_korean_and_skips_old_words(self):
        self.learn(1)
        self.today = SAT + timedelta(days=8)
        self.learn(2)
        out = self.handle(_tap(f"recap:{self.today}"))
        self.assertEqual(out, "ok: ôn tuần 2 cụm")
        audio = self.tg.voice.call_args.args[0].decode()
        self.assertIn("단어1 좀 주세요Cho tôi nghĩa1단어1 좀 주세요", audio)
        self.assertNotIn("단어0", audio)
        self.assertIn(("Cho tôi nghĩa1", recap.VI_VOICE, tts.NATURAL), self.spoken[-1])
        self.assertEqual(self.handle(_tap(f"recap:{self.today}")), "duplicate")

    def test_recap_adds_words_often_wrong(self):
        self.learn(1)
        self.answer(self.ask("단어0"), [0])
        self.today = SAT + timedelta(days=20)
        self.learn(1)
        self.assertEqual(recap.recap_words(self.store, self.today), ["단어1", "단어0"])

    def test_recap_without_audio_fails_so_button_comes_back(self):
        self.learn(3)
        with patch("bot.recap.tts_many", side_effect=lambda items: [None] * len(items)), \
             self.assertRaises(RuntimeError):
            self.handle(_tap(f"recap:{SAT}"))
        self.assertNotIn(f"recap:{SAT}", self.store.kv)


if __name__ == "__main__":
    unittest.main()
