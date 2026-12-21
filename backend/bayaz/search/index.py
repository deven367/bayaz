from collections import defaultdict
from sqlite3 import Connection

from .normalize import literal, normalize_hindi, normalize_roman, normalize_urdu, token_spans
from .phonetic import phonetic, joined_keys

LEXEME_SCRIPTS = ("roman", "ur", "hi")
HEADWORD_COLUMNS = {"roman": "headword_roman", "ur": "headword_ur", "hi": "headword_hi"}
# Devanagari spellings of Perso-Arabic words vary in nukta and nasal marks (काने / क़ाने, आस्ताँ / आस्तां).
HINDI_LOOSE = str.maketrans({"\u093c": None, "\u0901": "\u0902"})


def lexeme_key(text: str, script: str) -> str:
    if script == "ur":
        return normalize_urdu(text)
    if script == "hi":
        return normalize_hindi(text).translate(HINDI_LOOSE)
    return phonetic(text)


def lexeme_patterns(conn: Connection, script: str) -> dict[str, set[str]]:
    patterns = defaultdict(set)
    column = HEADWORD_COLUMNS[script]
    if column not in {row["name"] for row in conn.execute("PRAGMA table_info(lexeme)")}:
        column = "NULL"  # A legacy schema before migration 006 has no Devanagari headwords.
    entries = conn.execute(
        f"""SELECT id AS lexeme_id, {column} AS text FROM lexeme WHERE text IS NOT NULL
            UNION ALL SELECT lexeme_id, text FROM lexeme_alias WHERE script = ?""",
        (script,),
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


def all_lexeme_patterns(conn: Connection) -> dict[str, dict[str, set[str]]]:
    return {script: lexeme_patterns(conn, script) for script in LEXEME_SCRIPTS}


def annotate_reading(
    conn: Connection, reading_id: str, patterns: dict[str, dict[str, set[str]]] | None = None
) -> bool:
    """Match glossary words in a reading. Existing spans keep their rowid and curated sense."""
    patterns = patterns or all_lexeme_patterns(conn)
    wanted = {}
    for line in conn.execute("""
        SELECT verse_id, line_no, script, text FROM reading_line
        JOIN reading ON reading.id = reading_id WHERE reading_id = ? AND script IN ('roman', 'ur', 'hi')
    """, (reading_id,)):
        script = line["script"]
        for start, end, lexemes in lexeme_spans(line["text"], script, patterns[script]):
            for lexeme_id in sorted(lexemes):
                wanted[line["line_no"], script, start, lexeme_id] = (line["verse_id"], end)
    existing = {
        (row["line_no"], row["script"], row["start_char"], row["lexeme_id"]): row["end_char"]
        for row in conn.execute(
            "SELECT line_no, script, start_char, lexeme_id, end_char FROM verse_lexeme WHERE reading_id = ?",
            (reading_id,),
        )
    }
    stale = [key for key, end in existing.items() if key not in wanted or wanted[key][1] != end]
    conn.executemany(
        """DELETE FROM verse_lexeme
           WHERE reading_id = ? AND line_no = ? AND script = ? AND start_char = ? AND lexeme_id = ?""",
        ((reading_id, *key) for key in stale),
    )
    missing = [key for key in wanted if key not in existing or key in stale]
    conn.executemany(
        """INSERT INTO verse_lexeme (verse_id, reading_id, line_no, script, lexeme_id, start_char, end_char)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        ((wanted[key][0], reading_id, key[0], key[1], key[3], key[2], wanted[key][1])
         for key in sorted(missing)),
    )
    return bool(stale or missing)


def annotate_all(conn: Connection) -> int:
    """Re-match every reading after the glossary changes; return how many readings changed."""
    patterns = all_lexeme_patterns(conn)
    changed = 0
    for (reading_id,) in conn.execute("SELECT id FROM reading ORDER BY rowid").fetchall():
        if annotate_reading(conn, reading_id, patterns):
            index_reading(conn, reading_id)
            changed += 1
    return changed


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
