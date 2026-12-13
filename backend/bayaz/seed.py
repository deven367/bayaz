from collections.abc import Sequence
from sqlite3 import Connection
from uuid import UUID, uuid5

from .capture import CaptureInput, ReadingInput, RecordingInput, add_reading, add_recording, insert_capture
from .db import atomic
from .domain import repository as repo
from .search.index import index_reading

FANA = "Fana Nizami Kanpuri"
GHALIB = "Mirza Ghalib"
MIR = "Mir Taqi Mir"
WORK_TITLE = "Ahl-e-Dair-o-Haram Rah Gae"
REKHTA_GHAZAL = "https://rekhta.org/ghazals/ahl-e-dair-o-haram-rah-gae-fana-nizami-kanpuri-ghazals"
STAGE_SOURCE = "https://www.khusrau.com/ehl-e-dair/"
SOURCES = {
    10: ("Rekhta", "https://rekhta.org/couplets/dair-nahiin-haram-nahiin-dar-nahiin-aastaan-nahiin-mirza-ghalib-couplets-1"),
    11: ("Rekhta · Miriyat", "https://www.rekhta.org/miiriyaat/dair-o-haram-se-guzre-ab-dil-hai-ghar-hamaaraa-meer-taqi-meer-miiriyaat?lang=ur"),
    12: ("Diwan-e-Ghalib", "https://falsafa.ai/works/mirza-ghalib-diwan-e-ghalib-74ed4c/86-ishrat-e-qatra-hai-darya-mein-fana-ho-jaana/translation/"),
}
SEED_NAMESPACE = UUID("ab3c58f7-2d83-4e32-9352-8bc705ba374b")
YOUTUBE_WATCH = "https://www.youtube.com/watch?v="
MATLA_VIDEO_ID = "834kEIz34QU"
MATLA_VIDEO_TITLE = "Ahl-e-Dair-o-Haram Rah Gae | Fana Nizam Kanpuri | Fareed Ayaz & Abu Muhammad Qawwal"
LEGACY_MATLA_URL = YOUTUBE_WATCH + "BY8oyF1xyCs"
RAZI_VIDEO_ID = "z4-UzLM64e0"
KABIR_VIDEO_ID = "7z9dM2E1Zl8"
SEED_CHANNELS = (
    (
        "The Dream Journey", "UC0kcaJDne8ywNbjRzjL8xCQ", "Qawwali & Ghazal · Karachi",
        "Intimate studio & Razi Manzil sessions documenting Pakistani classical and Sufi qawwali.",
    ),
    (
        "ajab shahar - kabir project", "UC5-91Znw3ZFC4hsX-cHmG_g", "Bhakti, Sufi & Baul · Kabir Project",
        "Curated by Shabnam Virmani (ajabshahar.com). Many videos include human Hindi & English subtitles.",
    ),
)

# The Devanagari lines are editorial transliterations of the Urdu text.
VERSES = (
    (
        FANA, ("Ahl-e-dair-o-haram rah gae", "Tere diwane kam rah gae"),
        ("اہلِ دیر و حرم رہ گئے", "ترے دیوانے کم رہ گئے"),
        ("अहल-ए-दैर-ओ-हरम रह गए", "तिरे दीवाने कम रह गए"),
        ("dair-o-haram", "fana"),
        (
            "The people of the temple and sanctuary remain. Few of your devotees are left.",
            "People who keep up appearances outlast those whose love makes them reckless.",
            "The two sacred precincts frame a question about devotion. What survives when devotion costs the devotee something?",
        ),
    ),
    (
        FANA, ("Mit gae manzilon ke nishan", "Sirf naqsh-e-qadam rah gae"),
        ("مٹ گئے منزلوں کے نشاں", "صرف نقشِ قدم رہ گئے"),
        ("मिट गए मंज़िलों के निशाँ", "सिर्फ़ नक़्श-ए-क़दम रह गए"),
        ("safar",),
        (
            "The signs of the destinations have vanished. Only footprints remain.",
            "The lovers leave evidence of their efforts after the promised destination fades.",
            "The trace of a practice remains available when its promised destination can no longer be pictured.",
        ),
    ),
    (
        FANA, ("Hum ne har shai sanwari magar", "Un ki zulfon ke kham rah gae"),
        ("ہم نے ہر شے سنواری مگر", "ان کی زلفوں کے خم رہ گئے"),
        ("हम ने हर शै सँवारी मगर", "उन की ज़ुल्फ़ों के ख़म रह गए"),
        ("aaina",),
        (
            "We set everything in order, but the bends in the beloved's curls remained.",
            "The one thing the lover could not straighten is part of what made the beloved irresistible.",
            "The curl leaves room for mystery after every attempt to arrange the world.",
        ),
    ),
    (
        FANA, ("Be-takalluf wo auron se hain", "Naz uthane ko hum rah gae"),
        ("بے تکلف وہ اوروں سے ہیں", "ناز اٹھانے کو ہم رہ گئے"),
        ("बे-तकल्लुफ़ वो औरों से हैं", "नाज़ उठाने को हम रह गए"),
        ("dard",),
        (
            "The beloved is at ease with others. We are left to indulge their airs.",
            "Others get easy company. The lover who cares most does the patient work of intimacy.",
            "A devotee may read the uneven burden as a test of service without assurance of reward.",
        ),
    ),
    (
        FANA, ("Rind jannat mein ja bhi chuke", "Waiz-e-mohtaram rah gae"),
        ("رند جنت میں جا بھی چکے", "واعظِ محترم رہ گئے"),
        ("रिंद जन्नत में जा भी चुके", "वाइज़-ए-मोहतरम रह गए"),
        ("rind-waiz", "dair-o-haram"),
        (
            "The drinkers have already entered paradise. The respected preacher has been left behind.",
            "The scandalous drinkers get there first, making the preacher's reputation the butt of the joke.",
            "Salvation inverts the social order. Outsiders arrive before the person most certain of the rules.",
        ),
    ),
    (
        FANA, ("Dekh kar teri taswir ko", "Aaina ban ke hum rah gae"),
        ("دیکھ کر تیری تصویر کو", "آئینہ بن کے ہم رہ گئے"),
        ("देख कर तेरी तस्वीर को", "आईना बन के हम रह गए"),
        ("aaina", "fana"),
        (
            "Having looked at your portrait, we remained there, turned into a mirror.",
            "The lover carries an image so completely that their own face seems to give way to it.",
            "The mirror suggests a self made receptive enough to receive a likeness without owning it.",
        ),
    ),
    (
        FANA, ("Ai Fana teri taqdir mein", "Sari duniya ke gham rah gae"),
        ("اے فناؔ تیری تقدیر میں", "ساری دنیا کے غم رہ گئے"),
        ("ऐ फ़ना तेरी तक़दीर में", "सारी दुनिया के ग़म रह गए"),
        ("fana", "dard"),
        (
            "O Fana, all the world's sorrows were left in your fate.",
            "The poet addresses himself as though every grief in the world had been handed down to him.",
            "The pen name suggests dissolution. As the individual self thins, the sorrows it can carry grow.",
        ),
    ),
    (
        FANA, ("Jab bhi khat likhne baithe unhein", "Sirf le kar qalam rah gae"),
        ("جب بھی خط لکھنے بیٹھے انہیں", "صرف لے کر قلم رہ گئے"),
        ("जब भी ख़त लिखने बैठे उन्हें", "सिर्फ़ ले कर क़लम रह गए"),
        ("dard",),
        (
            "Whenever we sat down to write to them, all we did was take the pen in hand.",
            "The pen makes the silence visible. The lover can begin the gesture but cannot send the words.",
            "The halt before writing makes room for a longing too large to put into an address.",
        ),
    ),
    (
        FANA, ("Paas manzil ke maut aa gayi", "Jab sirf do qadam rah gae"),
        ("پاس منزل کے موت آ گئی", "جب صرف دو قدم رہ گئے"),
        ("पास मंज़िल के मौत आ गई", "जब सिर्फ़ दो क़दम रह गए"),
        ("safar", "fana"),
        (
            "Death came near the destination, when only two steps remained.",
            "The small distance still to go makes the interruption unbearable.",
            "The couplet leaves the destination tantalizingly close as the traveler's claim on the journey ends.",
        ),
    ),
    (
        GHALIB, ("Dair nahi haram nahi dar nahi aastaan nahi", "Baithe hain rahguzar pe hum ghair hamein uthaye kyun"),
        ("دیر نہیں حرم نہیں در نہیں آستاں نہیں", "بیٹھے ہیں رہگزر پہ ہم غیر ہمیں اٹھائیں کیوں"),
        ("दैर नहीं हरम नहीं दर नहीं आस्ताँ नहीं", "बैठे हैं रहगुज़र पे हम ग़ैर हमें उठाएँ क्यूँ"),
        ("dair-o-haram", "fana"),
        (
            "This is no temple, sanctuary, door, or threshold. We are on the road. Why should strangers make us move?",
            "The lover who has no place of their own claims the ordinary right to sit on a shared road.",
            "The roadside becomes room for a seeker who cannot be placed within any of the named precincts.",
        ),
    ),
    (
        MIR, ("Dair-o-haram se guzre ab dil hai ghar hamara", "Hai khatm us aable par sair-o-safar hamara"),
        ("دیر و حرم سے گزرے اب دل ہے گھر ہمارا", "ہے ختم اس آبلے پر سیر و سفر ہمارا"),
        ("दैर-ओ-हरम से गुज़रे अब दिल है घर हमारा", "है ख़त्म उस आबले पर सैर-ओ-सफ़र हमारा"),
        ("dair-o-haram", "safar"),
        (
            "We passed beyond temple and sanctuary. The heart is now our home, and our journey ends at that blister.",
            "The traveler finally comes to rest in the tender place that years of walking have raised.",
            "The heart becomes a dwelling, and the blister carries the bodily cost of reaching it.",
        ),
    ),
    (
        GHALIB, ("Ishrat-e-qatra hai darya mein fana ho jana", "Dard ka had se guzarna hai dawa ho jana"),
        ("عشرتِ قطرہ ہے دریا میں فنا ہو جانا", "درد کا حد سے گزرنا ہے دوا ہو جانا"),
        ("इशरत-ए-क़तरा है दरिया में फ़ना हो जाना", "दर्द का हद से गुज़रना है दवा हो जाना"),
        ("fana", "dard"),
        (
            "The drop's delight is to dissolve into the river. Pain passing its limit becomes medicine.",
            "The experience changes its nature at the extreme. Pain pushed far enough brings its own relief.",
            "The drop enters the greater body of water through dissolution, a way of imagining joy in fana.",
        ),
    ),
)

MOTIFS = {
    "dair-o-haram": "Dair-o-Haram",
    "fana": "Fana",
    "aaina": "Aaina",
    "rind-waiz": "Rind & Waiz",
    "safar": "Safar",
    "dard": "Dard",
}

LEXEMES = (
    ("dair", "دیر", "Arabic", "temple or monastery", "A house of worship, often paired with haram.", ("der",), ()),
    ("haram", "حرم", "Arabic", "sacred precinct or sanctuary", "A place set apart for worship.", (), ()),
    ("deewane", "دیوانے", "Persian", "mad lovers or devotees", "A love that others may call madness.", ("diwane", "divane"), ()),
    ("naqsh-e-qadam", "نقشِ قدم", "Arabic", "footprint or trace of a step", "A trace outlasting the traveler.", ("naqsh e kadam",), ()),
    ("kham", "خم", "Persian", "bend, curve, or curl", "A turn in the beloved's hair or in the lover's path.", (), ()),
    ("naaz", "ناز", "Persian", "coyness or cherished airs", "The liberties afforded to the beloved.", ("naz",), ()),
    ("rind", "رند", "Persian", "tavern-goer or free spirit", "A figure who tests the authority of the preacher.", (), ()),
    ("waiz", "واعظ", "Arabic", "preacher or moral admonisher", "The voice of public piety in the ghazal.", ("wa'iz",), ()),
    ("aaina", "آئینہ", "Persian", "mirror", "Reflection, receptivity, and self-recognition.", ("aina", "ā.īna"), ()),
    ("fana", "فنا", "Arabic", "passing away or dissolution", "The loss of separate selfhood. Also the poet's pen name.", ("fanaa",), ()),
    ("gham", "غم", "Arabic", "sorrow or grief", "Grief as the lover's portion.", (), ()),
    ("qalam", "قلم", "Arabic", "pen", "The possibility of writing to an absent beloved.", ("kalam",), ()),
    ("manzil", "منزل", "Arabic", "destination, station, or stopping place", "A stage in the journey as well as its goal.", ("manzilon",), ("منزلوں",)),
    ("aastaan", "آستاں", "Persian", "threshold", "The place where one waits at the door.", ("astan",), ("آستان",)),
    ("ishrat", "عشرت", "Arabic", "delight or enjoyment", "Joy encountered in letting go.", (), ()),
)


DEVANAGARI_WORDS = {
    "dair": "दैर", "haram": "हरम", "deewane": "दीवाने", "naqsh-e-qadam": "नक़्श-ए-क़दम",
    "kham": "ख़म", "naaz": "नाज़", "rind": "रिंद", "waiz": "वाइज़", "aaina": "आईना",
    "fana": "फ़ना", "gham": "ग़म", "qalam": "क़लम", "manzil": "मंज़िल", "aastaan": "आस्ताँ",
    "ishrat": "इशरत",
}
SUNG_ROMAN = ("Ahl-e-dair-o-haram reh gaye", "Tere deewane kam reh gaye")
SUNG_HINDI = ("अहल-ए-दैर-ओ-हरम रह गए", "तेरे दीवाने कम रह गए")


def seed_verse_id(position: int) -> str:
    return str(uuid5(SEED_NAMESPACE, f"verse:{position}"))


def fill_devanagari(conn: Connection, verse_id: str, roman: Sequence[str], hindi: Sequence[str]) -> None:
    """Upgrade only matching seed readings without touching annotations or existing lines."""
    for (reading_id,) in conn.execute("SELECT id FROM reading WHERE verse_id = ?", (verse_id,)):
        lines = repo.get_reading(conn, reading_id)["lines"]
        if any(line["script"] == "hi" for line in lines):
            continue
        if [line["text"] for line in lines if line["script"] == "roman"] != list(roman):
            continue
        conn.executemany(
            "INSERT INTO reading_line (reading_id, line_no, script, text) VALUES (?, ?, 'hi', ?)",
            [(reading_id, i, text) for i, text in enumerate(hindi, 1)],
        )
        index_reading(conn, reading_id)


def load_seed(conn: Connection) -> int:
    with atomic(conn):
        added = _load_seed(conn)
        seed_channels(conn)
        upgrade_matla_recording(conn)
        added += seed_channel_verses(conn)
        conn.executemany(
            "UPDATE lexeme SET headword_hi = ? WHERE id = ? AND headword_hi IS NULL",
            [(hi, str(uuid5(SEED_NAMESPACE, f"lexeme:{roman}"))) for roman, hi in DEVANAGARI_WORDS.items()],
        )
        return added


def _load_seed(conn: Connection) -> int:
    for name, takhallus in (
        (FANA, "Fana"), ("Fana Bulandshahri", "Fana"), (GHALIB, "Ghalib"), (MIR, "Mir"),
    ):
        repo.ensure_person(conn, name, takhallus)
    for slug, label in MOTIFS.items():
        conn.execute("INSERT INTO motif (id, slug, label) VALUES (?, ?, ?) ON CONFLICT(slug) DO NOTHING",
                     (repo.new_id(), slug, label))
    for roman, urdu, origin, gloss, resonance, roman_aliases, urdu_aliases in LEXEMES:
        lexeme_id = str(uuid5(SEED_NAMESPACE, f"lexeme:{roman}"))
        conn.execute("""
            INSERT INTO lexeme (id, headword_roman, headword_ur, origin, gloss, resonance)
            VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(headword_roman, headword_ur, gloss) DO NOTHING
        """, (lexeme_id, roman, urdu, origin, gloss, resonance))
        lexeme_id = conn.execute("""
            SELECT id FROM lexeme WHERE headword_roman = ? AND headword_ur = ? AND gloss = ?
        """, (roman, urdu, gloss)).fetchone()[0]
        conn.execute("""
            INSERT INTO sense (id, lexeme_id, gloss, notes) VALUES (?, ?, ?, ?) ON CONFLICT(id) DO NOTHING
        """, (str(uuid5(SEED_NAMESPACE, f"sense:{roman}")), lexeme_id, gloss, resonance))
        for script, aliases in (("roman", roman_aliases), ("ur", urdu_aliases)):
            conn.executemany("""
                INSERT INTO lexeme_alias (lexeme_id, script, text) VALUES (?, ?, ?) ON CONFLICT DO NOTHING
            """, ((lexeme_id, script, alias) for alias in aliases))

    work_id = str(uuid5(SEED_NAMESPACE, "work:ahl-e-dair-o-haram"))
    conn.execute("""
        INSERT INTO work (id, title, radif, qafiya_family) VALUES (?, ?, 'rah gae', '-am')
        ON CONFLICT(id) DO NOTHING
    """, (work_id, WORK_TITLE))

    added = 0
    for index, (poet, roman, urdu, hindi, motifs, notes) in enumerate(VERSES, start=1):
        verse_id = seed_verse_id(index)
        if conn.execute("SELECT 1 FROM verse WHERE id = ?", (verse_id,)).fetchone():
            fill_devanagari(conn, verse_id, roman, hindi)
            if index == 1:
                fill_devanagari(conn, verse_id, SUNG_ROMAN, SUNG_HINDI)
            continue
        stage = 8 <= index <= 9
        source_title, source_url = SOURCES.get(index, ("Rekhta", REKHTA_GHAZAL))
        if stage:
            source_title, source_url = "The Khusrau Circle · stage tradition", STAGE_SOURCE
        role = {1: "matla", 7: "maqta", 8: "stage_addition", 9: "stage_addition"}.get(index, "body")
        insert_capture(conn, CaptureInput(
            roman_lines=roman, urdu_lines=urdu, hindi_lines=hindi, poet_name=poet,
            attribution_status="traditional" if stage else "accepted",
            source_title=source_title, source_url=source_url, motifs=motifs,
            work_title=WORK_TITLE if index <= 9 else None, radif="rah gae" if index <= 9 else None,
            reading_kind="performed" if stage else "published",
            literal=notes[0], majazi=notes[1], haqiqi=notes[2],
        ), verse_id, position=index if index <= 9 else None, role=role, work_id=work_id,
            claim_rationale="Sung with the ghazal; authorship is uncertain in the performance tradition." if stage else None,
            claim_locator=f"Couplet {index}" if index <= 7 else None,
        )
        if index == 1:
            seed_matla(conn, verse_id, list(urdu))
        added += 1
    return added


def seed_matla(conn: Connection, verse_id: str, urdu: list[str]) -> None:
    performed = add_reading(conn, verse_id, ReadingInput(
        kind="performed", source_label="As sung",
        roman_lines=SUNG_ROMAN, hindi_lines=SUNG_HINDI, urdu_lines=urdu,
    ))
    claim = repo.add_claim(
        conn, verse_id, "Fana Bulandshahri", "disputed",
        "A competing credit reported in YouTube upload notes. Rekhta credits Fana Nizami Kanpuri.",
        repo.ensure_source(conn, "Popular YouTube upload notes (reported)", None),
        locator="Upload description (specific upload unverified)",
    )
    conn.execute("""
        INSERT INTO claim_evidence (id, claim_id, source_id, stance, locator)
        VALUES (?, ?, ?, 'contradicting', 'Poet credit')
    """, (repo.new_id(), claim["id"], repo.ensure_source(conn, "Rekhta", REKHTA_GHAZAL)))
    for performer, title, video in (
        ("Munni Begum", "Ahel Dair-e-Haram Reh Gaye · An Evening With Munni Begum", "mbLVkjiwU5g"),
        ("Munshi Raziuddin & Sons", "Ahlay dar o haram reh gaey · 1992 qawwali", "X0MJP1R98fU"),
        ("Fareed Ayaz & Abu Muhammad", MATLA_VIDEO_TITLE, MATLA_VIDEO_ID),
    ):
        add_recording(conn, verse_id, RecordingInput(
            performer=performer, title=title, url=YOUTUBE_WATCH + video,
            timestamp="0:00", note="Track-start cue for the opening couplet.",
        ), performed["id"])


def seed_channels(conn: Connection) -> None:
    conn.executemany("""
        INSERT OR IGNORE INTO channel (id, name, url, channel_id, tradition, notes)
        VALUES (?, ?, ?, ?, ?, ?)
    """, (
        (str(uuid5(SEED_NAMESPACE, f"channel:{channel_id}")), name,
         f"https://www.youtube.com/channel/{channel_id}", channel_id, tradition, notes)
        for name, channel_id, tradition, notes in SEED_CHANNELS
    ))


def upgrade_matla_recording(conn: Connection) -> None:
    old = conn.execute("""
        SELECT recording.id FROM recording JOIN occurrence ON occurrence.recording_id = recording.id
        WHERE url = ? AND verse_id = ?
    """, (LEGACY_MATLA_URL, seed_verse_id(1))).fetchone()
    if old is None:
        return
    url = YOUTUBE_WATCH + MATLA_VIDEO_ID
    existing = conn.execute("SELECT id FROM recording WHERE url = ?", (url,)).fetchone()
    if existing is None:
        conn.execute("""
            UPDATE recording SET url = ?, external_id = ?,
                title = CASE WHEN title = 'Ehl-e Dair-o Haram · private gathering' THEN ? ELSE title END
            WHERE id = ?
        """, (url, MATLA_VIDEO_ID, MATLA_VIDEO_TITLE, old["id"]))
    else:
        # Keep occurrence IDs so bookmarks and parent-occurrence links stay valid.
        conn.execute("""
            UPDATE occurrence
            SET recording_id = ?, seq = seq + (SELECT coalesce(max(seq), 0) FROM occurrence WHERE recording_id = ?)
            WHERE recording_id = ?
        """, (existing["id"], existing["id"], old["id"]))
        conn.execute("DELETE FROM recording WHERE id = ?", (old["id"],))


def seed_channel_verses(conn: Connection) -> int:
    kabir_source = {
        "poet_name": "Kabir",
        "attribution_status": "accepted",
        "source_title": "Ajab Shahar / Kabir Project · Vidya Rao translation",
        "source_url": YOUTUBE_WATCH + KABIR_VIDEO_ID,
        "reading_kind": "performed",
    }
    entries = (
        (
            CaptureInput(
                urdu_lines=["جب اہلِ خرد دیر و حرم ڈھونڈھ رہے تھے", "دیوانے ترا نقشِ قدم ڈھونڈھ رہے تھے"],
                roman_lines=[
                    "Jab ahl-e-khirad dair-o-haram dhoondh rahe the",
                    "Diwane tera naqsh-e-qadam dhoondh rahe the",
                ],
                hindi_lines=["जब अहल-ए-ख़िरद दैर-ओ-हरम ढूँढ रहे थे", "दीवाने तिरा नक़्श-ए-क़दम ढूँढ रहे थे"],
                literal=(
                    "While the wise were searching for the temple and the sanctuary, "
                    "the lovers were searching for your footprints."
                ),
                poet_name="Munshi Raziuddin Ahmed Khan", attribution_status="traditional",
                source_title="The Dream Journey", source_url=YOUTUBE_WATCH + RAZI_VIDEO_ID,
                motifs=["dair-o-haram", "safar"], reading_kind="performed",
            ),
            RAZI_VIDEO_ID, "Fareed Ayaz & Abu Muhammad Qawwal",
            "Jab Ehle Khirad Dair o Haram Dhoond Rahe Thay", 0, "base",
        ),
        (
            CaptureInput(
                **kabir_source,
                hindi_lines=[
                    "कबीरा इस संसार में तो भाँति भाँति के लोग",
                    "सबसे हिल-मिल चालिए, ज्यों नदी नाव संयोग",
                ],
                roman_lines=[
                    "Kabira is sansar mein to bhaanti bhaanti ke log",
                    "Sabse hil-mil chaaliye, jyon nadi naav sanyog",
                ],
                literal=(
                    "Kabir says, in this world there are people of all sorts and kinds; meet with everyone, "
                    "walk together, like a boat flows with the river."
                ),
                motifs=["safar", "sangat"],
            ),
            KABIR_VIDEO_ID, "Mukhtiyar Ali", "Chadariya Jheeni Re Jheeni", 64492, "girah",
        ),
        (
            CaptureInput(
                **kabir_source,
                hindi_lines=["चदरिया झीनी रे झीनी", "राम नाम रस बीनी, चदरिया"],
                roman_lines=["Chadariya jheeni re jheeni", "Ram naam ras beeni, chadariya"],
                literal="This cloth — fine, so fine! Woven with the flavour of Ram's name.",
                haqiqi=(
                    "Kabir, the weaver-mystic, compares the human body and life to a delicately woven cloth dyed "
                    "in remembrance — wear this fragile fabric with care and return it unstained."
                ),
                motifs=["fana", "chadar"],
            ),
            KABIR_VIDEO_ID, "Mukhtiyar Ali", "Chadariya Jheeni Re Jheeni", 169926, "base",
        ),
    )
    added = 0
    for index, (payload, video_id, performer, title, timestamp, role) in enumerate(entries, start=13):
        verse_id = seed_verse_id(index)
        if conn.execute("SELECT 1 FROM verse WHERE id = ?", (verse_id,)).fetchone():
            if index == 13:
                fill_devanagari(conn, verse_id, payload.roman_lines, payload.hindi_lines)
                if not conn.execute(
                    "SELECT 1 FROM interpretation WHERE verse_id = ? AND kind = 'literal'", (verse_id,)
                ).fetchone():
                    repo.add_interpretation(conn, verse_id, "literal", payload.literal, None)
            continue
        verse = insert_capture(conn, payload, verse_id)
        if index == 13:
            source_id = repo.ensure_source(conn, "Sufinama", "https://sufinama.org/kalaam/munshi-raziuddin-ahmad-kalaam")
            conn.execute("""
                INSERT INTO claim_evidence (id, claim_id, source_id, stance, locator)
                VALUES (?, ?, ?, 'supporting', 'Opening couplet')
            """, (repo.new_id(), verse["claims"][0]["id"], source_id))
        repo.add_occurrence(
            conn, verse_id, performer, title, YOUTUBE_WATCH + video_id, "youtube", video_id,
            timestamp, role, "Opening doha" if role == "girah" else None,
        )
        added += 1
    return added
