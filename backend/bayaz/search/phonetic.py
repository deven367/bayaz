import re

from .normalize import ROMAN_CONNECTORS, content_tokens, normalize_roman

# Apply multi-letter spellings before single-letter substitutions.
RULES = (
    (re.compile(r"^kh[wv]a"), "kha"),
    (re.compile(r"^dair$"), "der"),
    (re.compile(r"(?<=[a-z])(?:ei|ai)(?=n$)"), "e"),
    (re.compile(r"aa+"), "a"),
    (re.compile(r"ee+|ii+"), "i"),
    (re.compile(r"oo+|uu+"), "u"),
    (re.compile(r"[vw]"), "w"),
    (re.compile(r"q"), "k"),
)
JOINED_RULES = (
    (re.compile(r"^([ae]hl)[ei]?d(?:ai|e)r[ou]?haram$"), r"\1derharam"),
    (re.compile(r"^d(?:ai|e)r[ou]?haram$"), "derharam"),
    (re.compile(r"^naksh[ei]?kadam$"), "nakshkadam"),
)


def phonetic_word(word: str) -> str:
    for pattern, replacement in RULES + JOINED_RULES:
        word = pattern.sub(replacement, word)
    return word


def phonetic(text: str) -> str:
    normalized = re.sub(r"\ba ina\b", "aina", normalize_roman(text))
    return " ".join(phonetic_word(word) for word in normalized.split())


def joined_keys(text: str) -> set[str]:
    """Index nearby words with and without connective particles."""
    variants = set()
    for tokens in (text.split(), content_tokens(text, ROMAN_CONNECTORS)):
        for start in range(len(tokens)):
            for length in range(2, min(5, len(tokens) - start) + 1):
                variants.add("".join(tokens[start:start + length]))
    return variants
