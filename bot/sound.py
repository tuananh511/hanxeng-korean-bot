"""Biến âm tiếng Hàn: viết một đằng, vào câu nghe một nẻo.

`spoken` cho biết cả cụm nghe thế nào khi nói liền, `romanize` và `reading` phiên âm Latin,
`shifts` chỉ ra chỗ nào đổi âm và theo luật nào. Tính bằng luật nên không phải tin AI.

Chỉ gồm các luật đều và hay gặp. Âm phụ thuộc từ (không suy ra được từ chữ viết) nằm ở LEXICAL.
"""
import re
from typing import NamedTuple

ONSETS = list("ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ")
VOWELS = list("ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ")
CODAS = [""] + list("ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ")

ROM_ONSET = dict(zip(ONSETS, "g kk n d tt r m b pp s ss _ j jj ch k t p h".split())) | {"ㅇ": ""}
ROM_VOWEL = dict(zip(VOWELS, "a ae ya yae eo e yeo ye o wa wae oe yo u wo we wi yu eu ui i".split()))
ROM_CODA = {"": "", "ㄱ": "k", "ㄴ": "n", "ㄷ": "t", "ㄹ": "l", "ㅁ": "m", "ㅂ": "p", "ㅇ": "ng"}

# đứng cuối âm tiết chỉ còn 7 âm
CLOSED = {
    **{c: "ㄱ" for c in "ㄱㄲㅋㄳㄺ"}, **{c: "ㄷ" for c in "ㄷㅅㅆㅈㅊㅌㅎ"}, **{c: "ㅂ" for c in "ㅂㅍㅄㄿ"},
    **{c: "ㄹ" for c in "ㄹㄼㄽㄾㅀ"}, **{c: "ㄴ" for c in "ㄴㄵㄶ"}, **{c: "ㅁ" for c in "ㅁㄻ"}, "ㅇ": "ㅇ", "": "",
}
SPLIT = {"ㄳ": "ㄱㅆ", "ㄵ": "ㄴㅈ", "ㄺ": "ㄹㄱ", "ㄻ": "ㄹㅁ", "ㄼ": "ㄹㅂ", "ㄽ": "ㄹㅆ", "ㄾ": "ㄹㅌ", "ㄿ": "ㄹㅍ", "ㅄ": "ㅂㅆ"}
TENSE = dict(zip("ㄱㄷㅂㅅㅈ", "ㄲㄸㅃㅆㅉ"))
PUFF = dict(zip("ㄱㄷㅈ", "ㅋㅌㅊ"))
NASAL = {"ㄱ": "ㅇ", "ㄷ": "ㄴ", "ㅂ": "ㅁ"}
PUFF_BEFORE_H = {
    "ㄱ": ("", "ㅋ"), "ㄺ": ("ㄹ", "ㅋ"), "ㄷ": ("", "ㅌ"), "ㅅ": ("", "ㅌ"), "ㅆ": ("", "ㅌ"), "ㅌ": ("", "ㅌ"),
    "ㅈ": ("", "ㅊ"), "ㅊ": ("", "ㅌ"), "ㄵ": ("ㄴ", "ㅊ"), "ㅂ": ("", "ㅍ"), "ㅍ": ("", "ㅍ"), "ㄼ": ("ㄹ", "ㅍ"), "ㅄ": ("", "ㅍ"),
}
STEM_LG = "읽맑밝늙긁굵붉묽"   # gốc động/tính từ ㄺ: gặp ㄱ thì đọc ㄹ + ㄲ
STEM_LM = "젊닮굶옮곪"         # gốc động/tính từ ㄻ: phụ âm sau căng lên
PAUSE_AFTER = "은는을를"       # sau trợ từ thường ngắt nhẹ nên không nối sang từ sau

# (chữ viết, chữ gần cách đọc hơn). Hai vế phải cùng độ dài.
LEXICAL = [(re.compile(a), b) for a, b in (
    ("무슨 일", "무슨 닐"), ("할 일", "할 릴"), ("서울역", "서울력"), ("강남역", "강남녁"), ("지하철역", "지하철력"),
    ("꽃잎", "꽃닙"), ("깻잎", "깻닙"), ("십육", "십뉵"), ("한국 요리", "한국 뇨리"), ("한국 여행", "한국 녀행"),
    ("한국 영화", "한국 녕화"), ("못 일어", "못 닐어"), ("맛없", "맏없"),
    ("일주일", "일쭈일"), ("결정", "결쩡"), ("출장", "출짱"), ("실수", "실쑤"), ("열심히", "열씸히"),
    ("사건", "사껀"), ("조건", "조껀"), ("문법", "문뻡"), ("인기", "인끼"), ("한자", "한짜"), ("여권", "여꿘"),
    ("손가락", "손까락"), ("발가락", "발까락"), ("물고기", "물꼬기"), ("비빔밥", "비빔빱"), ("아침밥", "아침빱"),
    ("술집", "술찝"), ("용돈", "용똔"), ("치과", "치꽈"), ("안과", "안꽈"), ("내과", "내꽈"), ("성격", "성껵"),
    ("글자", "글짜"),
)]
_L_CODA = "[" + "".join(chr(0xAC00 + i * 28 + CODAS.index("ㄹ")) for i in range(19 * 21)) + "]"
# đuôi -(으)ㄹ: 할 수 있다, 갈 거예요, 할게요
FUTURE = [(re.compile(f"(?<={_L_CODA}){a}"), b) for a, b in (
    (r" 수(?= ?[있없])", " 쑤"), (r" 거(?=[예야에])", " 꺼"), (r"게(?=요|\W|$)", "께"),
)]

RULES = {
    "noi": ("Nối âm", "phụ âm cuối nhảy sang đầu âm sau khi âm sau bắt đầu bằng ㅇ"),
    "mui": ("Hóa mũi", "âm cuối k/t/p gặp n hoặc m thì thành ng/n/m; r đứng sau phụ âm thường thành n"),
    "cang": ("Căng âm", "sau âm cuối k/t/p, các âm g/d/b/s/j đọc căng thành kk/tt/pp/ss/jj"),
    "bat": ("Bật hơi", "ㅎ gặp g/d/b/j thì hai âm nhập lại, bật hơi thành k/t/p/ch"),
    "h": ("ㅎ biến mất", "ㅎ ở cuối gặp nguyên âm thì không đọc nữa"),
    "ngac": ("Ngạc hóa", "ㄷ, ㅌ ở cuối gặp i thì thành j, ch"),
    "l": ("Hóa L", "n và l đứng cạnh nhau thì cả hai thành l"),
    "tuong_lai": ("Căng sau đuôi -ㄹ", "sau dạng -ㄹ (할, 갈…), âm đầu của 수, 거, 게 đọc căng lên"),
    "rieng": ("Âm riêng của từ", "chỗ này không theo luật chung, nghe rồi nhớ theo từ"),
}
TEACH_ORDER = ("noi", "mui", "cang", "h", "bat", "tuong_lai", "ngac", "l")  # dễ gặp trước


class Shift(NamedTuple):
    written: str   # hai âm tiết như trên chữ viết, vd "밥 먹"
    alone: str     # phiên âm khi đọc rời, vd "bap·meok"
    heard: str     # phiên âm khi nói liền, vd "bam·meong"
    rule: str      # khóa trong RULES


def is_hangul(ch: str) -> bool:
    return "가" <= ch <= "힣"


def _split(ch: str) -> list[str]:
    n = ord(ch) - 0xAC00
    return [ONSETS[n // 588], VOWELS[n % 588 // 28], CODAS[n % 28]]


def _join(onset: str, vowel: str, coda: str) -> str:
    return chr(0xAC00 + ONSETS.index(onset) * 588 + VOWELS.index(vowel) * 28 + CODAS.index(coda))


def _meet(char: str, coda: str, onset: str, vowel: str, spaced: bool) -> tuple[str, str, str | None]:
    """Âm cuối gặp âm đầu của âm tiết sau → (âm cuối mới, âm đầu mới, luật)."""
    closed = CLOSED[coda]
    if not coda:
        return coda, onset, None

    if onset == "ㅎ":
        if coda in "ㄷㅌ" and vowel in "ㅣㅕ" and not spaced:
            return "", "ㅊ", "ngac"
        if spaced:
            coda = closed
        return (*PUFF_BEFORE_H[coda], "bat") if coda in PUFF_BEFORE_H else (closed, onset, None)

    if coda in "ㅎㄶㅀ":
        rest = {"ㅎ": "", "ㄶ": "ㄴ", "ㅀ": "ㄹ"}[coda]
        if onset == "ㅇ":
            return "", rest or "ㅇ", "h"
        if onset in PUFF:
            return rest, PUFF[onset], "bat"
        if onset == "ㅅ":
            return rest, "ㅆ", "cang"
        if onset == "ㄴ":
            return ("ㄹ", "ㄹ", "l") if coda == "ㅀ" else ("ㄴ", "ㄴ", "mui" if coda == "ㅎ" else None)
        return closed, onset, None

    if onset == "ㅇ":
        if coda == "ㅇ":
            return coda, onset, None
        if spaced:  # sang từ khác: khép lại rồi mới nối. Trước ya/yeo/yo/yu hay chen thêm n nên không đoán
            return (closed, onset, None) if vowel in "ㅑㅕㅛㅠ" else ("", closed, "noi")
        if coda in "ㄷㅌㄾ" and vowel in "ㅣㅕ":
            return ("ㄹ" if coda == "ㄾ" else ""), ("ㅈ" if coda == "ㄷ" else "ㅊ"), "ngac"
        return (*SPLIT[coda], "noi") if coda in SPLIT else ("", coda, "noi")

    if onset in TENSE:
        if not spaced and coda == "ㄺ" and onset == "ㄱ" and char in STEM_LG:
            return "ㄹ", "ㄲ", "cang"
        if coda == "ㄼ" and char == "밟":
            return "ㅂ", TENSE[onset], "cang"
        stem = coda in "ㄵㄾ" or (coda == "ㄼ" and char != "덟") or char in STEM_LM
        if closed in NASAL or (stem and not spaced):
            return closed, TENSE[onset], "cang"
    if closed in NASAL and onset in "ㄴㅁㄹ":
        return NASAL[closed], "ㄴ" if onset == "ㄹ" else onset, "mui"
    if closed in "ㅁㅇ" and onset == "ㄹ":
        return closed, "ㄴ", "mui"
    if closed + onset in ("ㄴㄹ", "ㄹㄴ"):
        return "ㄹ", "ㄹ", "l"
    return closed, onset, None


def _analyse(text: str) -> tuple[str, list[tuple[int, int, str]]]:
    """→ (cách đọc, [(vị trí âm trước, vị trí âm sau, luật)]). Cách đọc dài đúng bằng text."""
    adjusted, forced = text, {}
    for rule, table in (("rieng", LEXICAL), ("tuong_lai", FUTURE)):
        for pattern, replacement in table:
            for m in list(pattern.finditer(adjusted)):
                for i, new in enumerate(replacement, m.start()):
                    if adjusted[i] != new:
                        onset_changed = _split(adjusted[i])[0] != _split(new)[0]
                        forced[i if onset_changed else i + 1] = rule  # ghi theo âm đứng sau
                adjusted = adjusted[:m.start()] + replacement + adjusted[m.end():]

    out = [_split(ch) if is_hangul(ch) else ch for ch in adjusted]
    marks = []
    for i, cur in enumerate(out):
        if isinstance(cur, str):
            continue
        spaced = i + 1 < len(out) and out[i + 1] == " "
        j = i + 2 if spaced else i + 1
        pause = spaced and adjusted[i] in PAUSE_AFTER and i > 0 and is_hangul(adjusted[i - 1])
        if pause or j >= len(out) or isinstance(out[j], str):
            cur[2] = CLOSED[cur[2]]
            continue
        nxt = out[j]
        if spaced and adjusted[j:j + 2] == "여기" and CLOSED[cur[2]] not in ("", "ㅇ"):
            cur[2], nxt[0], rule = "", CLOSED[cur[2]], "noi"
        else:
            cur[2], nxt[0], rule = _meet(adjusted[i], cur[2], nxt[0], nxt[1], spaced)
        rule = forced.get(j, rule)
        if rule:
            marks.append((i, j, rule))
    return "".join(s if isinstance(s, str) else _join(*s) for s in out), marks


def spoken(text: str) -> str:
    """Cách cả cụm nghe thấy khi nói liền, ghi bằng Hangul: '밥 먹는' → '밤 멍는'."""
    return _analyse(text)[0]


def romanize(heard: str, sep: str = "") -> str:
    """Phiên âm Latin của chuỗi ĐÃ qua `spoken`."""
    parts, prev_coda = [], ""
    for ch in heard:
        if not is_hangul(ch):
            parts.append(ch)
            if ch != " ":  # nói liền thì l + r qua khoảng trắng vẫn là l + l
                prev_coda = ""
            continue
        onset, vowel, coda = _split(ch)
        first = "l" if onset == "ㄹ" and prev_coda == "ㄹ" else ROM_ONSET[onset]
        if parts and sep and parts[-1].isalpha():
            parts.append(sep)
        parts.append(first + ROM_VOWEL[vowel] + ROM_CODA[CLOSED[coda]])
        prev_coda = coda
    return "".join(parts)



def reading(text: str) -> str:
    """Phiên âm cả cụm để đọc theo. Nối âm sang từ sau thì giữ nguyên hình từ và đánh dấu ‿:
    화장실 어디예요 → hwajangsil‿eodiyeyo, dễ đọc hơn hwajangsi reodiyeyo."""
    heard, marks = _analyse(text)
    linked = {j for i, j, _ in marks if j == i + 2 and CLOSED[_split(text[i])[2]] and not _split(heard[i])[2]
              and _split(text[j])[0] == "ㅇ"}
    parts, prev_coda = [], ""
    for i, ch in enumerate(heard):
        if i + 1 in linked:  # khoảng trắng ngay trước âm được nối
            moved = _split(heard[i + 1])[0]
            parts.append(("l" if moved == "ㄹ" else ROM_ONSET[moved]) + "‿")
        elif i in linked:
            _, vowel, prev_coda = _split(ch)
            parts.append(ROM_VOWEL[vowel] + ROM_CODA[CLOSED[prev_coda]])
        elif is_hangul(ch):
            onset, vowel, coda = _split(ch)
            first = "l" if onset == "ㄹ" and prev_coda == "ㄹ" else ROM_ONSET[onset]
            parts.append(first + ROM_VOWEL[vowel] + ROM_CODA[CLOSED[coda]])
            prev_coda = coda
        else:
            parts.append(ch)
            if ch != " ":
                prev_coda = ""
    return "".join(parts)


def shifts(text: str) -> list[Shift]:
    """Các chỗ đổi âm trong cụm, theo thứ tự xuất hiện."""
    heard, marks = _analyse(text)
    return [
        Shift(
            text[i:j + 1],
            f"{romanize(text[i])}·{romanize(text[j])}",
            romanize(heard[i] + heard[j], sep="·"),
            rule,
        )
        for i, j, rule in marks
    ]
