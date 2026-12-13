"""Find attributed text in the notebook and poetry archives. Lookup never writes claims."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from difflib import SequenceMatcher
from functools import lru_cache
from html import unescape
from http.client import HTTPException
import json
import re
from sqlite3 import Connection
from time import monotonic
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .domain import repository as repo
from .search.normalize import normalize
from .search.phonetic import phonetic

AJAB = "https://www.ajabshahar.com"
ARCHIVES = {"Rekhta": "https://www.rekhta.org", "Sufinama": "https://sufinama.org", "Hindwi": "https://www.hindwi.org"}
LANGUAGE = {"hi": "hi", "ur": "ur", "roman": "en"}
FETCH_ERRORS = (OSError, ValueError, HTTPException)
UNNAMED = {"unknown", "anonymous", "traditional", "multiple poets", "अज्ञात", "نامعلوم"}


def fetch(url: str) -> str:
    request = Request(url, headers={"User-Agent": "Bayaz/0.1 (poetry source lookup)"})
    with urlopen(request, timeout=7) as response:
        data = response.read(6_000_001)
        if len(data) > 6_000_000:
            raise ValueError("Archive response too large")
        return data.decode("utf-8-sig")


def fingerprint(text: str, script: str) -> str:
    # Compare entire lines. Never infer a poet from a refrain, surname or pen name alone.
    words = normalize(text)
    if len(words.split()) < 3 or len(words) < 10:
        return ""
    if script == "roman":
        words = phonetic(text.replace(".", ""))
    if script == "hi":
        words = words.replace("़", "").replace("ँ", "ं")
    return words.replace(" ", "")


def plain(html: str) -> str:
    return " ".join(unescape(re.sub("<[^>]*>", "", html)).split())


def song_lines(song: dict):
    """Some concerts have separate bylines for different poems within one song."""
    title = (song.get("songTitle") or {}).get("englishTransliteration")
    if not isinstance(title, str) or not title or not isinstance(song.get("id"), int):
        return
    url = f"{AJAB}/songs/details/{song['id']}/{quote(title.replace(' ', '-'), safe='-')}"
    names = {}
    for poet in song.get("poets") or []:
        if not isinstance(poet, dict) or not isinstance(poet.get("name"), str):
            return
        roman = re.split(r"\s+&\s+", poet.get("name") or "")
        hindi = re.split(r"\s+(?:और|&)\s+", poet.get("hindiName") or "")
        for i, name in enumerate(roman):
            names[normalize(name)] = name
            if len(roman) == len(hindi) and hindi[i]:
                names[normalize(hindi[i])] = name
    poets = set(names.values())
    for script, field in (("hi", "original"), ("roman", "transliteration")):
        body = (song.get("songText") or {}).get(field) or ""
        if not isinstance(body, str):
            continue
        author = next(iter(poets)) if len(poets) == 1 else None
        for block in re.split(r"<(?:br\b[^>]*|/(?:h[1-6]|p|div))>", body, flags=re.I):
            line = plain(block)
            if re.match(r"^[-–—]\s+", line):
                author = names.get(normalize(line[1:]))
                continue
            if re.search(r"<h[1-6]\b", block, re.I):
                # A new title precedes its byline. Never give it the previous credit.
                if len(poets) > 1 and line:
                    author = None
                continue
            if author and normalize(author) not in UNNAMED:
                yield script, line, author, f"Ajab Shahar · {title}", url
                # Some editors print both halves of a couplet on one line.
                if "," in line:
                    left, right = line.split(",", 1)
                    for half in (left, right):
                        if len(normalize(half).split()) >= 4:
                            yield script, half, author, f"Ajab Shahar · {title}", url


@lru_cache(maxsize=1)
def song_index(hour: int) -> tuple[dict, dict]:
    """Cache a public text index. No notebook content is sent to Ajab Shahar."""
    payload = json.loads(fetch(AJAB + "/api/songs/getPublishedSongs"))
    if not isinstance(payload, dict) or not isinstance(payload.get("songs"), list):
        raise ValueError("Unexpected song catalogue")
    index = defaultdict(list)
    by_word = defaultdict(set)
    for song in payload["songs"]:
        if not isinstance(song, dict) or not all(isinstance(song.get(k), dict) for k in ("songTitle", "songText")):
            continue
        for script, text, name, title, url in song_lines(song):
            if key := fingerprint(text, script):
                index[script, key].append((text, name, title, url))
                for word in normalize(text).split():
                    if len(word) >= 3:
                        by_word[script, word].add(key)
    return dict(index), dict(by_word)


def song_matches(wanted: dict, index: dict, by_word: dict):
    # Oral versions can vary by a word. Require two distinct lines to corroborate
    # a near match in the same source and by the same poet, even in a medley.
    possible = defaultdict(dict)
    for (lang, key), lines in wanted.items():
        for text, name, title, url in index.get((lang, key), ()):
            possible[lang, name, title, url][key] = (key, text)
        if len(key) < 14 or len(key) > 240:
            continue
        seen = set()
        candidates = set()
        for word in set(normalize(lines[0]["text"]).split()):
            keys = by_word.get((lang, word), ())
            candidates.update(seen.intersection(keys))
            seen.update(keys)
        for other in sorted(candidates):
            if other == key or abs(len(other) - len(key)) > len(key) // 4:
                continue
            if SequenceMatcher(None, key, other, autojunk=False).ratio() >= 0.88:
                for _, name, title, url in index[lang, other]:
                    possible[lang, name, title, url].setdefault(key, (other, None))
    for (lang, name, title, url), matches in possible.items():
        distinct = {source_key for source_key, _ in matches.values()}
        for key, (_, text) in matches.items():
            if text or len(distinct) >= 2:
                yield lang, key, text, name, title, url


def search_cards(html: str, archive: str):
    # These archives share a result-card format. Ignore books, dictionary entries,
    # recordings, poet pages and prose, which can mention a poem without crediting it.
    for card in re.split(r"""<div\b[^>]*\bclass=['"]genricMatchCard['"][^>]*>""", html)[1:]:
        card = card.partition("</div>")[0]
        link = re.search(r"""<a\b[^>]*href=['"](/(?:ghazals|couplets|nazms|kalaam|dohe|pad|kavita|"""
                         r"""rubaiyat|sher|geet|bhajan|kafi|miiriyaat)/[\w-]+(?:\?lang=\w+)?)['"][^>]*>(.*?)</a>""",
                         card, re.S)
        credit = re.search(r"<h6[^>]*>(.*?)</h6>", card, re.S)
        if not link or not credit:
            continue
        name = plain(credit[1])
        if not name or normalize(name) in UNNAMED:
            continue
        for line in re.split(r"</?br\s*/?>", link[2], flags=re.I):
            yield plain(line), name, archive, ARCHIVES[archive] + link[1]


def search_archive(archive: str, line: dict) -> list:
    params = urlencode({"q": line["text"], "lang": LANGUAGE[line["script"]]})
    return list(search_cards(fetch(f"{ARCHIVES[archive]}/search/all?{params}"), archive))


def find_authors(conn: Connection, verse_id: str, *, script: str | None = None,
                 line_no: int | None = None, reading_id: str | None = None) -> dict:
    preferred = repo.require_verse(conn, verse_id)["preferred_reading_id"]
    if reading_id and reading_id != preferred:
        raise ValueError("The preferred reading changed. Reopen the verse before searching.")
    reading_id = preferred
    lines = repo.get_reading(conn, reading_id)["lines"]
    wanted = defaultdict(list)
    for line in lines:
        key = fingerprint(line["text"], line["script"])
        if key:
            wanted[line["script"], key].append(line)
    hits = defaultdict(dict)
    unavailable = []

    def match(lang, text, name, title, url, key=None):
        for line in wanted.get((lang, key or fingerprint(text, lang)), ()):
            numbers = hits[name, title, url, lang]
            exact = bool(text and normalize(text) == normalize(line["text"]))
            numbers[line["line_no"]] = numbers.get(line["line_no"], False) or exact

    if line_no is not None or script is not None:
        chosen = next((line for line in lines if line["script"] == script and line["line_no"] == line_no), None)
        if not chosen or script not in LANGUAGE or not fingerprint(chosen["text"], script):
            raise ValueError("Pick a distinctive line of at least three words.")
        if len(chosen["text"]) > 300:
            raise ValueError("Choose a shorter line for archive search.")
        archives = ["Rekhta", "Sufinama"] + (["Hindwi"] if script == "hi" else [])
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs = {a: pool.submit(search_archive, a, chosen) for a in archives}
            for archive, job in jobs.items():
                try:
                    for row in job.result():
                        match(script, *row)
                except FETCH_ERRORS:
                    unavailable.append(archive)
    else:
        for row in conn.execute("""
            SELECT DISTINCT l.script, l.text, a.person_name, a.status, s.title, s.url
            FROM reading_line l JOIN reading r ON r.id = l.reading_id
            JOIN authorship a ON a.verse_id = r.verse_id
            JOIN claim_evidence e ON e.claim_id = a.id JOIN source s ON s.id = e.source_id
            WHERE r.verse_id != ? AND a.status IN ('accepted','supported','traditional')
              AND e.stance = 'supporting' AND s.url != ''
        """, (verse_id,)):
            match(row["script"], row["text"], row["person_name"],
                  f"Bayāz ({row['status']}) · {row['title']}", row["url"])
        if any(lang in {"hi", "roman"} for lang, _ in wanted):
            try:
                for lang, key, *row in song_matches(wanted, *song_index(int(monotonic() // 3600))):
                    match(lang, *row, key=key)
            except FETCH_ERRORS:
                unavailable.append("Ajab Shahar")

    matches = [
        {"person_name": name, "source_title": title, "url": url, "script": lang,
         "line_numbers": sorted(numbers), "exact": sum(numbers.values())}
        for (name, title, url, lang), numbers in hits.items()
    ]
    matches.sort(key=lambda m: (-len(m["line_numbers"]), -m["exact"], m["person_name"]))
    return {"reading_id": reading_id, "matches": matches, "unavailable": unavailable}


def save_evidence(conn: Connection, verse_id: str, *, reading_id: str, person_name: str, source_title: str,
                  url: str, script: str, line_numbers: list[int]) -> dict:
    """Keep a partial match out of the whole-verse authorship ranking."""
    if repo.require_verse(conn, verse_id)["preferred_reading_id"] != reading_id:
        raise ValueError("The preferred reading changed. Look up the lines again.")
    lines = repo.get_reading(conn, reading_id)["lines"]
    numbers = set(line_numbers)
    if not numbers or not numbers.issubset({l["line_no"] for l in lines if l["script"] == script}):
        raise ValueError("The cited lines do not belong to this reading.")
    relation = "authorship" if numbers == {l["line_no"] for l in lines} else "excerpt"
    locator = f"{script} · lines " + ", ".join(map(str, sorted(numbers)))
    claim = conn.execute("""
        SELECT claim.id FROM claim JOIN person ON person.id = claim.person_id
        WHERE verse_id = ? AND relation = ? AND person.name = ?
        ORDER BY status = 'rejected', claim.rowid LIMIT 1
    """, (verse_id, relation, person_name.strip())).fetchone()
    if claim and conn.execute("""
        SELECT 1 FROM claim_evidence e JOIN source s ON s.id = e.source_id
        WHERE e.claim_id = ? AND e.stance = 'supporting' AND e.locator = ? AND s.url = ?
    """, (claim["id"], locator, url)).fetchone():
        return repo.get_claim(conn, claim["id"])
    source_id = repo.ensure_source(conn, source_title.strip(), url)
    if not claim:
        return repo.add_claim(conn, verse_id, person_name.strip(), "suggested", None, source_id,
                              locator=locator, relation=relation)
    conn.execute("""
        INSERT INTO claim_evidence (id, claim_id, source_id, stance, locator)
        VALUES (?, ?, ?, 'supporting', ?) ON CONFLICT DO NOTHING
    """, (repo.new_id(), claim["id"], source_id, locator))
    return repo.get_claim(conn, claim["id"])
