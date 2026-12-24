"""Only the letters of Nepali and English.

The speech service is told to expect Nepali and English, and still answers now and then in
the letters of another language, most often a neighbour of Nepal: মিঠু for मिठो.
"""

import re

# Letters of other alphabets. Latin letters with accents, Greek ones (as in 5 µm) and
# signs are left alone.
_FOREIGN = (
    "\u0400-\u08ff\u0980-\u1ccf\u2e80-\u2fff\u3001-\ua6ff\ua800-\ua8df\ua900-\uab2f"
    "\uabc0-\ud7ff\uf900-\ufaff\ufb13-\ufdff\ufe70-\ufefe\uff66-\uffdc"
)
_FOREIGN_LETTER = re.compile(f"[{_FOREIGN}]")
# Unicode has the same letter at the same place in each of these alphabets, from Bengali
# to Malayalam, as in Devanagari.
_FIRST, _LAST, _SIZE, _DEVANAGARI = 0x0980, 0x0D7F, 0x80, 0x0900
_SPECIAL = {
    "ৎ": "त्", "ৰ": "र", "ৱ": "व", "ড়": "ड", "ঢ়": "ढ", "য়": "य", "ੰ": "ं", "ੱ": "",
}
_DOT_BELOW = "\u09bc\u0a3c\u0abc\u0b3c\u0cbc"  # not used in Nepali


def foreign_letters(text: str) -> int:
    """How many letters are neither Nepali nor English."""
    return len(_FOREIGN_LETTER.findall(text))


def is_one_word_of_a_neighbour(text: str) -> bool:
    """Whether to_nepali_letters() is enough: the rest shows it was heard right."""
    words = [word for word in text.split() if foreign_letters(word)]
    return len(words) == 1 < len(text.split()) and all(
        _FIRST <= ord(letter) <= _LAST for letter in _FOREIGN_LETTER.findall(words[0])
    )


def to_nepali_letters(text: str) -> str:
    """Letters of the neighbours become the Nepali letters with the same sound. Others,
    such as Korean ones, have no such letter and are taken out."""
    if not foreign_letters(text):
        return text
    text = "".join(map(_to_nepali_letter, text))
    text = re.sub(r"\s+([,.?!।])", r"\1", re.sub(r"\s+", " ", text)).strip()
    return text if any(map(str.isalnum, text)) else ""


def _to_nepali_letter(letter: str) -> str:
    if not _FOREIGN_LETTER.match(letter):
        return letter
    if letter in _SPECIAL:
        return _SPECIAL[letter]
    if letter in _DOT_BELOW or not _FIRST <= ord(letter) <= _LAST:
        return ""
    return chr(_DEVANAGARI + (ord(letter) - _FIRST) % _SIZE)
