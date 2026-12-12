from collections import defaultdict
from difflib import SequenceMatcher
import re
from sqlite3 import Connection

from ..domain.repository import get_summary
from .index import lexeme_patterns, lexeme_spans, lexeme_token
from .normalize import CONNECTORS, NORMALIZERS, content_tokens, literal, normalize, query_script
from .phonetic import joined_keys, phonetic


def contains_phrase(text: str, query: str) -> bool:
    return bool(query and re.search(r"(?<!\w)" + re.escape(query) + r"(?!\w)", text))


def ordered_phrase(haystack: list, needle: list) -> bool:
    return bool(needle) and any(
        haystack[start:start + len(needle)] == needle for start in range(len(haystack) - len(needle) + 1)
    )


def fts_term(term: str) -> str:
    return '"' + term.replace('"', '""') + '"'


def candidate_ids(conn: Connection, normalized: str, phonetics: str, script: str, lexemes: list[set[str]]) -> set[int]:
    connectors = CONNECTORS[script]
    roman = script == "roman"
    terms = content_tokens(normalized, connectors)[:32]
    keys = content_tokens(phonetics, connectors)[:32]
    clauses = []
    for column, tokens in (("normalized" if roman else "script", terms), ("phonetic", keys if roman else [])):
        if tokens:
            clauses.append(column + ":(" + " AND ".join(
                fts_term(token) + ("*" if len(token) < 3 else "") for token in dict.fromkeys(tokens)
            ) + ")")
    if roman:
        clauses.extend("joined:" + fts_term("".join(tokens)) for tokens in (terms, keys) if tokens)
    if lexemes:
        clauses.append("cross_script:(" + " AND ".join(
            "(" + " OR ".join(fts_term(lexeme_token(key)) for key in sorted(group)) + ")"
            for group in lexemes
        ) + ")")
    candidates = set()
    if clauses:
        expression = " OR ".join(clauses)
        candidates.update(row[0] for row in conn.execute(
            "SELECT rowid FROM search_token WHERE search_token MATCH ?", (expression,)
        ))
    # Individual trigrams retain candidates even when several query words use a different spelling.
    grams = list(dict.fromkeys(
        token[index:index + 3] for token in (*terms, *keys) for index in range(len(token) - 2)
    ))[:96]
    if grams:
        candidates.update(row[0] for row in conn.execute(
            """SELECT rowid FROM search_trigram
               WHERE search_trigram MATCH ? ORDER BY rank LIMIT 600""",
            (" OR ".join(map(fts_term, grams)),),
        ))
    return candidates


def approximate(query: list[str], text: list[str]) -> bool:
    if not query:
        return False

    def similar(needle: str, word: str) -> bool:
        if needle == word or (len(query) == 1 and word.startswith(needle)):
            return True
        if len(needle) < 3:
            return False
        return SequenceMatcher(None, needle, word, autojunk=False).ratio() >= 0.75

    return any(
        all(similar(needle, word) for needle, word in zip(query, text[start:], strict=False))
        for start in range(len(text) - len(query) + 1)
    )


def match_text(text: str, query_literal: str, normalized: str, phonetics: str, script: str) -> tuple[float, str]:
    connectors = CONNECTORS[script]
    roman = script == "roman"
    normalized_text = NORMALIZERS[script](text)
    if script == "hi":
        if not ordered_phrase(normalized_text.split(), normalized.split()):
            return 0.0, ""
        return (100.0, "exact") if contains_phrase(literal(text), query_literal) else (85.0, "normalized")
    if contains_phrase(literal(text), query_literal):
        return 100.0, "exact"
    if contains_phrase(normalized_text, normalized):
        return 85.0, "normalized"
    text_key = phonetic(text) if roman else normalized_text
    text_tokens = content_tokens(text_key, connectors)
    keys = content_tokens(phonetics, connectors)
    # Joined forms and spelling variants share the same phonetic tier.
    if ordered_phrase(text_tokens, keys):
        return (70.0, "phonetic") if roman else (85.0, "normalized")
    if roman and (
        (len(keys) == 1 and keys[0] in joined_keys(text_key))
        or (len(keys) > 1 and "".join(keys) in text_key.split())
    ):
        return 70.0, "phonetic"
    if approximate(keys, text_tokens):
        return 40.0, "approximate"
    return 0.0, ""


def cross_script_match(
    lines: list[dict], spans: list[dict], query_spans: list[set[str]], target_script: str
) -> str | None:
    if not query_spans:
        return None
    groups = defaultdict(dict)
    connectors = CONNECTORS[target_script]
    for span in spans:
        if span["script"] == target_script:
            key = (span["start_char"], span["end_char"])
            groups[span["line_no"]].setdefault(key, set()).add(span["lexeme_id"])
    for line in lines:
        if line["script"] != target_script:
            continue
        text = line["text"]
        matches = list(groups[line["line_no"]].items())
        for start in range(len(matches) - len(query_spans) + 1):
            window = matches[start:start + len(query_spans)]
            keys = [ids for _, ids in window]
            if not all(wanted & actual for wanted, actual in zip(query_spans, keys, strict=True)):
                continue
            gaps = (text[left[0][1]:right[0][0]] for left, right in zip(window, window[1:]))
            if all(set(normalize(gap).split()) <= connectors for gap in gaps):
                return text
    return None


def query_lexeme_groups(conn: Connection, query: str, script: str) -> list[set[str]]:
    if script == "hi":
        return []
    remaining = []
    cursor = 0
    matches = lexeme_spans(query, script, lexeme_patterns(conn, script))
    for start, end, _ in matches:
        remaining.append(query[cursor:start])
        cursor = end
    remaining.append(query[cursor:])
    uncovered = set(NORMALIZERS[script](" ".join(remaining)).split()) - CONNECTORS[script]
    return [ids for _, _, ids in matches] if not uncovered else []


def search(conn: Connection, query: str, *, limit: int = 50) -> dict:
    source_script = query_script(query)
    normalized = NORMALIZERS[source_script](query)
    phonetics = phonetic(query) if source_script == "roman" else normalized
    result = {"query": query, "normalized": normalized, "phonetic": phonetics, "items": []}
    if not normalized:
        return result

    query_literal = literal(query)
    target_script = "roman" if source_script == "ur" else "ur"
    query_lexemes = query_lexeme_groups(conn, query, source_script)
    candidates = candidate_ids(conn, normalized, phonetics, source_script, query_lexemes)
    matches = {}
    for rowid in sorted(candidates):
        reading = conn.execute("""
            SELECT reading.id, verse_id, reading.id = verse.preferred_reading_id AS preferred,
                   coalesce(verse_activity.dil_count, 0) AS dil_count, verse.created_at,
                   verse.rowid AS verse_order
            FROM reading JOIN verse ON verse.id = verse_id
            LEFT JOIN verse_activity USING (verse_id) WHERE reading.rowid = ?
        """, (rowid,)).fetchone()
        if reading is None:
            continue
        lines = conn.execute(
            "SELECT line_no, script, text FROM reading_line WHERE reading_id = ? ORDER BY line_no", (reading["id"],)
        ).fetchall()
        same_script = [line["text"] for line in lines if line["script"] == source_script]
        if len(same_script) > 1:
            same_script.append("\n".join(same_script))
        score, kind, matched = 0.0, "", ""
        for line in same_script:
            line_score, line_kind = match_text(line, query_literal, normalized, phonetics, source_script)
            if line_score > score:
                score, kind, matched = line_score, line_kind, line
        if score < 60 and query_lexemes:
            spans = conn.execute("""
                SELECT line_no, script, start_char, end_char, lexeme_id FROM verse_lexeme WHERE reading_id = ?
                ORDER BY line_no, start_char
            """, (reading["id"],)).fetchall()
            cross = cross_script_match(lines, spans, query_lexemes, target_script)
            if cross:
                score, kind, matched = 60.0, "cross-script", cross
        if score:
            score += 5.0 if reading["dil_count"] else 0.0
            order = (-score, -reading["preferred"], reading["created_at"], reading["verse_order"], rowid)
            existing = matches.get(reading["verse_id"])
            if existing is None or order < existing[0]:
                matches[reading["verse_id"]] = (order, score, kind, matched)

    result["items"] = [
        {"verse": get_summary(conn, verse_id), "score": score, "match_kind": kind, "matched_text": matched}
        for verse_id, (_, score, kind, matched) in sorted(matches.items(), key=lambda pair: pair[1][0])[:limit]
    ]
    return result
