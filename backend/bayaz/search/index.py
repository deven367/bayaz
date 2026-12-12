from collections import defaultdict
from sqlite3 import Connection

from .normalize import literal, normalize_hindi, normalize_roman, normalize_urdu, token_spans
from .phonetic import phonetic, joined_keys


def lexeme_key(text: str, script: str) -> str:
    return normalize_urdu(text) if script == "ur" else phonetic(text)


def lexeme_patterns(conn: Connection, script: str) -> dict[str, set[str]]:
    patterns = defaultdict(set)
    entries = conn.execute(
        """SELECT id AS lexeme_id, CASE WHEN ? = 'ur' THEN headword_ur ELSE headword_roman END AS text
           FROM lexeme UNION ALL SELECT lexeme_id, text FROM lexeme_alias WHERE script = ?""",
        (script, script),
    )
    for entry in entries:
        key = lexeme_key(entry["text"], script)
        if key:
            patterns[key].add(entry["lexeme_id"])
    return patterns


def lexeme_spans(
    text: str, script: str, patterns: dict[str, set[str]]
) -> list[tuple[int, int, set[str]]]:
    spans = token_spans(text)
    limit = max((len(key.split()) for key in patterns), default=0)
    found = []
    start = 0
    while start < len(spans):
        start_char = spans[start][0]
        # A phonetic key can collapse two source words, as in a.ina.
        for end in range(min(len(spans), start + limit + 1), start, -1):
            end_char = spans[end - 1][1]
            key = lexeme_key(text[start_char:end_char], script)
            if key in patterns:
                found.append((start_char, end_char, patterns[key]))
                start = end
                break
        else:
            start += 1
    return found


def annotate_reading(conn: Connection, reading_id: str) -> None:
    conn.execute("DELETE FROM verse_lexeme WHERE reading_id = ?", (reading_id,))
    patterns = {script: lexeme_patterns(conn, script) for script in ("roman", "ur")}
    lines = conn.execute("""
        SELECT verse_id, line_no, script, text FROM reading_line
        JOIN reading ON reading.id = reading_id WHERE reading_id = ? AND script IN ('roman', 'ur')
    """, (reading_id,))
    for line in lines:
        script = line["script"]
        for start, end, lexemes in lexeme_spans(line["text"], script, patterns[script]):
            conn.executemany(
                """INSERT INTO verse_lexeme
                   (verse_id, reading_id, line_no, script, lexeme_id, start_char, end_char)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                ((line["verse_id"], reading_id, line["line_no"], script, lexeme_id, start, end)
                 for lexeme_id in sorted(lexemes)),
            )


def lexeme_token(lexeme_id: str) -> str:
    return "lex" + lexeme_id.replace("-", "")


def index_reading(conn: Connection, reading_id: str) -> None:
    rowid = conn.execute("SELECT rowid FROM reading WHERE id = ?", (reading_id,)).fetchone()[0]
    lines = conn.execute(
        "SELECT script, text FROM reading_line WHERE reading_id = ? ORDER BY line_no", (reading_id,)
    ).fetchall()
    roman = [line["text"] for line in lines if line["script"] == "roman"]
    normalized = "\n".join(map(normalize_roman, roman))
    phonetics = "\n".join(map(phonetic, roman))
    script = "\n".join(
        (normalize_hindi if line["script"] == "hi" else normalize_urdu)(line["text"])
        for line in lines if line["script"] != "roman"
    )
    joined = " ".join(sorted(joined_keys(normalized) | joined_keys(phonetics)))
    lexemes = " ".join(lexeme_token(row[0]) for row in conn.execute(
        "SELECT DISTINCT lexeme_id FROM verse_lexeme WHERE reading_id = ? ORDER BY lexeme_id",
        (reading_id,),
    ))
    conn.execute("DELETE FROM search_token WHERE rowid = ?", (rowid,))
    conn.execute("DELETE FROM search_trigram WHERE rowid = ?", (rowid,))
    conn.execute(
        """INSERT INTO search_token (rowid, literal, normalized, phonetic, script, joined, cross_script)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (rowid, "\n".join(literal(line["text"]) for line in lines), normalized, phonetics, script, joined, lexemes),
    )
    conn.execute(
        """INSERT INTO search_trigram (rowid, normalized, phonetic, script, joined)
           VALUES (?, ?, ?, ?, ?)""",
        (rowid, normalized, phonetics, script, joined),
    )


def rebuild(conn: Connection) -> None:
    """Rebuild derived search documents while preserving curated lexeme spans."""
    conn.execute("DELETE FROM search_token")
    conn.execute("DELETE FROM search_trigram")
    for (reading_id,) in conn.execute("SELECT id FROM reading"):
        index_reading(conn, reading_id)
