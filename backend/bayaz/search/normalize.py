import re
import unicodedata

URDU_LETTERS = str.maketrans({"ي": "ی", "ى": "ی", "ك": "ک", "ـ": "", "\u200c": "", "\u200d": ""})
ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\u0870-\u08ff\ufb50-\ufdff\ufe70-\ufeff]")
DEVANAGARI = re.compile(r"[\u0900-\u097f\ua8e0-\ua8ff\U00011b00-\U00011b5f]")
ROMAN_CONNECTORS = frozenset({"e", "i", "o", "u"})
URDU_CONNECTORS = frozenset({"و"})
CONNECTORS = {"roman": ROMAN_CONNECTORS, "ur": URDU_CONNECTORS, "hi": frozenset()}


def is_urdu(text: str) -> bool:
    return bool(ARABIC.search(text))


def query_script(text: str) -> str:
    if DEVANAGARI.search(text):
        return "hi"
    return "ur" if is_urdu(text) else "roman"


def literal(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def normalize_urdu(text: str) -> str:
    text = unicodedata.normalize("NFC", text).translate(URDU_LETTERS)
    return " ".join("".join(
        char if char.isalnum() else "" if unicodedata.category(char) in {"Mn", "Me"} else " "
        for char in text
    ).split())


def normalize_roman(text: str) -> str:
    text = unicodedata.normalize("NFD", text.casefold())
    text = "".join(char for char in text if unicodedata.category(char) != "Mn")
    text = re.sub(r"(?<=\w)[’ʻ'](?=\w)", "", text)
    return " ".join("".join(char if char.isalnum() else " " for char in text).split())


def normalize_hindi(text: str) -> str:
    text = unicodedata.normalize("NFC", text.replace("\u200c", "").replace("\u200d", "").casefold())
    return " ".join("".join(
        char if char.isalnum() or unicodedata.category(char).startswith("M") else " "
        for char in text
    ).split())


NORMALIZERS = {"hi": normalize_hindi, "ur": normalize_urdu, "roman": normalize_roman}


def normalize(text: str) -> str:
    return NORMALIZERS[query_script(text)](text)


def token_spans(text: str) -> list[tuple[int, int]]:
    spans = []
    start = None
    for index, char in enumerate(text):
        word_char = char.isalnum() or unicodedata.category(char).startswith("M") or char in "\u200c\u200d"
        apostrophe = (
            char in "’ʻ'" and start is not None and index + 1 < len(text) and text[index + 1].isalnum()
        )
        if word_char or apostrophe:
            if start is None:
                start = index
        elif start is not None:
            spans.append((start, index))
            start = None
    if start is not None:
        spans.append((start, len(text)))
    return spans


def content_tokens(text: str, connectors: frozenset[str]) -> list[str]:
    tokens = text.split()
    return [token for token in tokens if token not in connectors] or tokens
