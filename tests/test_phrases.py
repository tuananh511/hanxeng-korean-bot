"""Test biến âm, bài học theo cụm, nâng từ cũ thành cụm và quiz khó dần."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bot import lesson, review, tts  # noqa: E402
from bot.sound import RULES, TEACH_ORDER, reading, romanize, shifts, spoken  # noqa: E402
from test_core import _old_word, _word, make_cfg  # noqa: E402
from test_learning import Base  # noqa: E402

HEARD = {
    # nối âm
    "먹어요": "머거요", "읽어요": "일거요", "앉으세요": "안즈세요", "옷이 없어요": "오시 업써요", "값이": "갑씨",
    "옷 안": "오 단", "안 와요": "아 놔요", "책 있어요": "채 기써요", "맛있어요": "마시써요",
    # hóa mũi
    "밥 먹는 중이에요": "밤 멍는 중이에요", "입니다": "임니다", "작년": "장년", "없는": "엄는", "음료수": "음뇨수",
    "대통령": "대통녕", "독립": "동닙", "좋네요": "존네요", "못 먹어요": "몬 머거요",
    # căng âm
    "먹다": "먹따", "읽고": "일꼬", "앉다": "안따", "넓다": "널따", "젊다": "점따", "밟다": "밥따", "여덟 시": "여덜 시",
    "한국 사람": "한국 싸람", "좋습니다": "조씀니다",
    # bật hơi, ㅎ biến mất
    "못해요": "모태요", "좋다": "조타", "많다": "만타", "축하해요": "추카해요", "백화점": "배콰점",
    "좋아요": "조아요", "많이": "마니", "싫어요": "시러요", "괜찮아요": "괜차나요", "괜찮습니다": "괜찬씀니다",
    # ngạc hóa, hóa L
    "같이": "가치", "굳이": "구지", "닫혀요": "다쳐요", "연락": "열락", "일 년": "일 련", "뚫는": "뚤른",
    # đuôi tương lai, âm riêng của từ
    "할 수 있어요": "할 쑤 이써요", "갈 거예요": "갈 꺼예요", "제가 할게요": "제가 할께요",
    "무슨 일이에요?": "무슨 니리에요?", "맛없어요": "마덥써요", "십육": "심뉵", "일주일": "일쭈일",
    # không đổi, có ngắt sau trợ từ, có chữ khác
    "물 좀 주세요": "물 좀 주세요", "저는 이거": "저는 이거", "커피를 네 잔": "커피를 네 잔", "": "", "KTX 타요!": "KTX 타요!",
}


class SoundTest(unittest.TestCase):
    def test_connected_speech(self):
        for written, heard in HEARD.items():
            with self.subTest(written):
                self.assertEqual(spoken(written), heard)

    def test_romanize_heard_form(self):
        self.assertEqual(romanize(spoken("밥 먹는 중이에요")), "bam meongneun jungieyo")
        self.assertEqual(romanize(spoken("일 년")), "il lyeon")
        self.assertEqual(romanize("라면"), "ramyeon")

    def test_reading_keeps_word_shape_when_linking_to_next_word(self):
        for text, expected in {
            "화장실 어디예요?": "hwajangsil‿eodiyeyo?", "못 알아요": "mod‿arayo", "안 와요": "an‿wayo",
            "책 있어요": "chaeg‿isseoyo", "일 년": "il lyeon", "얼마예요?": "eolmayeyo?", "못 해요": "mo taeyo",
            "밥 먹는 중이에요": "bam meongneun jungieyo", "이거 주세요": "igeo juseyo", "무슨 일이에요?": "museun nirieyo?",
        }.items():
            with self.subTest(text):
                self.assertEqual(reading(text), expected)

    def test_shifts_compare_word_alone_with_word_in_phrase(self):
        first, second = shifts("밥 먹는")
        self.assertEqual(first, ("밥 먹", "bap·meok", "bam·meong", "mui"))
        self.assertEqual((second.written, second.rule), ("먹는", "mui"))
        self.assertEqual(shifts("물 좀 주세요"), [])
        self.assertEqual([s.rule for s in shifts("할 수 있어요")], ["tuong_lai", "noi"])
        self.assertEqual(shifts("무슨 일")[0][:3], ("슨 일", "seun·il", "seun·nil"))

    def test_every_rule_has_an_explanation(self):
        self.assertLessEqual({s.rule for text in HEARD for s in shifts(text)}, set(RULES))
        self.assertLessEqual(set(TEACH_ORDER), set(RULES))


class ValidPhraseTest(unittest.TestCase):
    def test_rejects_bad_lessons(self):
        self.assertTrue(lesson.is_valid(_word()))
        same_meaning = [{"ko": "이거 주세요", "vi": "CHO TÔI NƯỚC"}, {"ko": "빵 주세요", "vi": "bánh"}]
        for name, bad in {
            "lẫn chữ Latin": {"phrase": "물 please"},
            "lẫn chữ số": {"new_ko": "물 2개 주세요"},
            "từ khóa không có trong cụm": {"form": "밥"},
            "câu mới trùng cụm": {"new_ko": "물 좀 주세요"},
            "thiếu cụm thay từ": {"swaps": [{"ko": "빵 주세요", "vi": "bánh"}]},
            "cụm thay từ trùng nghĩa": {"swaps": same_meaning},
            "cụm quá dài": {"phrase": "물 한 잔만 더 주시겠어요?"},
            "câu mới quá dài": {"new_ko": "여기 물 한 잔만 더 가져다 주시겠어요?"},
            "swaps sai kiểu": {"swaps": "x"},
        }.items():
            with self.subTest(name):
                self.assertFalse(lesson.is_valid(_word() | bad))


class PhraseLessonTest(Base):
    def seed_old(self, ko, box=None):
        self.store.cmd("SADD", "ko_seen", ko)
        self.store.cmd("HSET", "words", ko, json.dumps(_old_word(ko)))
        if box is not None:
            self.store.cmd("HSET", "ko_box", ko, box)

    def word(self, ko):
        return json.loads(self.store.cmd("HGET", "words", ko))

    def test_lesson_plays_phrase_slow_then_twice_natural_then_swaps(self):
        self.gem.generate_json.side_effect = [(_word("물"), "m1")]
        self.learn(1)
        self.assertEqual([item[2] for item in self.spoken[0]], [tts.SLOW, tts.NATURAL, tts.NATURAL, tts.NATURAL])
        main, swaps = (c.args[0].decode() for c in self.tg.voice.call_args_list)
        self.assertEqual(main, "물 좀 주세요" * 3)
        self.assertEqual(swaps, "이거 좀 주세요빵 좀 주세요")

    def test_message_shows_what_changes_when_spoken(self):
        self.gem.generate_json.side_effect = [(_word("먹다", "ăn") | {"form": "먹는", "phrase": "밥 먹는 중이에요"}, "m1")]
        self.learn(1)
        text = self.tg.text.call_args.args[0]
        for part in ("bam meongneun jungieyo", "bap·meok → <b>bam·meong</b>", "Hóa mũi", "vào cụm thành <b>먹는</b>"):
            self.assertIn(part, text)

    def test_old_words_become_phrases_alternating_with_new_ones(self):
        self.seed_old("밥", box=4)
        self.seed_old("집", box=1)
        self.gem.generate_json.side_effect = [(_word(ko), "m1") for ko in ("집", "물", "밥", "빵")]
        out = [self.say("/hoc", update_id=i).split(" (")[0] for i in range(4)]
        self.assertEqual(out, ["ok: nâng từ cũ 집", "ok: học cụm #3 물", "ok: nâng từ cũ 밥", "ok: học cụm #4 빵"])
        self.assertEqual(self.store.cmd("SCARD", "ko_seen"), 4)
        self.assertEqual(self.store.cmd("HGET", "ko_box", "밥"), "4")  # giữ tiến độ
        self.assertEqual(self.word("밥")["phrase"], "밥 좀 주세요")
        self.assertEqual(self.store.lists["ko_untested"], ["집", "물", "밥", "빵"])

    def test_long_phrase_from_earlier_version_is_shortened(self):
        self.store.cmd("SADD", "ko_seen", "커피")
        self.store.cmd("HSET", "words", "커피", json.dumps(_word("커피") | {"phrase": "저는 아침마다 커피를 마셔요"}))
        self.gem.generate_json.side_effect = [(_word("커피"), "m1"), (_word("물"), "m1"), (_word("밥"), "m1")]
        self.assertIn("nâng từ cũ 커피", self.say("/hoc", update_id=1))
        self.assertEqual(self.word("커피")["phrase"], "커피 좀 주세요")
        self.say("/hoc", update_id=2)
        self.assertIn("học cụm", self.say("/hoc", update_id=3))  # không còn từ nào phải soạn lại

    def test_upgrade_keeps_the_known_word_even_if_gemini_rewrites_it(self):
        self.seed_old("밥")

        def generate(prompt, schema, validate):
            self.assertIn("'밥'", prompt)
            result = _word("밥") | {"ko": "밥을", "vi": "gạo"}
            self.assertTrue(validate(result))
            return result, "m1"

        self.gem.generate_json.side_effect = generate
        self.learn(1)
        self.assertEqual((self.word("밥")["ko"], self.word("밥")["vi"]), ("밥", "cơm"))
        self.assertEqual(list(self.store.hashes["words"]), ["밥"])

    def test_saved_word_still_works_with_previous_version(self):
        self.gem.generate_json.side_effect = [(_word("물"), "m1")]
        self.learn(1)
        self.assertLessEqual({"ko", "rom", "vi", "wrong_vi"}, set(self.word("물")))


class QuestionTest(Base):
    def test_gets_harder_with_box(self):
        w = _word("물")
        easy = review.make_question(w, 0)
        self.assertEqual((easy["ko"], easy["rate"]), ("물 좀 주세요", tts.EASY))
        asked = [review.make_question(w, 1) for _ in range(60)]
        self.assertEqual({q["ko"] for q in asked}, {"물 좀 주세요", "이거 좀 주세요", "빵 좀 주세요"})
        for q in asked:
            self.assertEqual({q["vi"], *q["wrong"]}, {"Cho tôi nước", "Cho tôi cái này", "Cho tôi bánh mì"})
            self.assertEqual(len(q["wrong"]), 2)
        for box in (2, 3, 4, 5):
            q = review.make_question(w, box)
            self.assertEqual((q["ko"], q["vi"], q["rate"]), ("물 있어요?", "Có nước không?", tts.NATURAL))

    def test_old_word_without_phrase_is_still_asked_alone(self):
        for box in (0, 1, 5):
            self.assertEqual(review.make_question(_old_word(), box)["ko"], "밥")

    def test_quiz_uses_box_and_hides_korean_unless_audio_fails(self):
        self.store.cmd("HSET", "ko_box", "물", 2)
        review.ask_words(make_cfg(), self.store, self.tg, [_word("물")])
        question, _, _, explanation = self.tg.quiz.call_args.args
        self.assertNotIn("물", question)
        self.assertEqual(explanation, "물 있어요? [mul‿isseoyo?] = Có nước không?")
        with patch("bot.review.tts_many", side_effect=lambda items: [None] * len(items)):
            review.ask_words(make_cfg(), self.store, self.tg, [_word("물")])
        self.assertIn("물 있어요?", self.tg.quiz.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
