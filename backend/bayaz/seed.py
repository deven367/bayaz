from collections.abc import Sequence
import json
from sqlite3 import Connection
from uuid import UUID, uuid5

from .capture import CaptureInput, ReadingInput, RecordingInput, add_reading, add_recording, insert_capture
from .db import atomic
from .domain import repository as repo
from .search.index import annotate_all, index_reading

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
        enrich_people(conn)
        added += seed_mehfil(conn)
        # New glossary words also underline verses that were stored before them.
        annotate_all(conn)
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
            claim_locator=f"Couplet {index}" if index <= 7 else None, detail=False,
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
        ), performed["id"], detail=False)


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


# Poet and poem context ------------------------------------------------------------------------------

PERFORMER = "Fareed Ayaz & Abu Muhammad"
ZAHEEN = "Baba Zaheen Shah Taji"
KABIR = "Kabir"
KAMAAL = "Kamaal Das"
BULLEH = "Bulleh Shah"
BAHU = "Sultan Bahu"

# (name, takhallus, lifespan, place, tradition, capsule, variants). Seeding fills only empty fields.
PEOPLE = (
    (FANA, "Fana", "1922–1988", "Kanpur, Uttar Pradesh", "Urdu ghazal",
     "A Kanpur mushaira poet whose plain, singable ghazals passed quickly into the qawwali repertoire.", ()),
    ("Fana Bulandshahri", "Fana", None, "Bulandshahr, Uttar Pradesh", "Urdu ghazal",
     "Credited in some upload notes for 'Ahl-e-Dair-o-Haram'; Rekhta credits Fana Nizami Kanpuri.", ()),
    (GHALIB, "Ghalib", "1797–1869", "Agra; Delhi", "Urdu & Persian ghazal",
     "Mirza Asadullah Khan Ghalib, the late-Mughal master who turned longing and doubt into wit.", ("Ghalib",)),
    (MIR, "Mir", "1723–1810", "Agra; Delhi; Lucknow", "Urdu ghazal",
     "Mir Muhammad Taqi, called Khuda-e-Sukhan, whose plain Urdu of heartbreak shaped the ghazal after him.",
     ("Meer Taqi Meer",)),
    ("Munshi Raziuddin Ahmed Khan", None, "1912–2003", "Hyderabad; Karachi", "Qawwal Bachchon ka Gharana",
     "Qawwal, scholar and poet of the Delhi gharana; father and teacher of Fareed Ayaz & Abu Muhammad.",
     ("Munshi Raziuddin",)),
    (KABIR, None, "c. 1440–1518", "Kashi (Varanasi)", "Nirgun bhakti · sant",
     "Weaver-poet of Banaras whose dohas and pads mock ritual on every side and point to the Ram within.",
     ("Kabir Das", "Kabira", "Sant Kabir")),
    (ZAHEEN, "Zaheen", "1902–1978", "Jaipur; Karachi", "Sufi kalam · Taji order",
     "Sufi master and poet named for his guide Baba Tajuddin of Nagpur; his Urdu kalam on the Named beyond "
     "every name is sung by Karachi's qawwals.", ("Baba Zaheen Shah", "Zaheen Shah Taji")),
    (KAMAAL, None, "15th–16th century (traditional)", "Kashi (Varanasi)", "Kabir panth",
     "Remembered as Kabir's son. Dohas credited to Kamaal often answer his father's, as the pivot answers the "
     "grindstone.", ("Kamaal", "Kamal")),
    (BULLEH, None, "1680–1757", "Kasur, Punjab", "Punjabi Sufi · Qadiri",
     "Poet of the Punjabi kafi and disciple of Shah Inayat Qadiri of Lahore; he tears down mosque, temple and "
     "book in favour of the Beloved in the heart.", ("Bulleh Shah", "Baba Bulleh Shah", "Bulle Shah")),
    (BAHU, "Bahu", "c. 1630–1691", "Shorkot, Jhang, Punjab", "Punjabi Sufi · Qadiri",
     "Punjabi Sufi whose abyat end on 'Hu', the name of God worn down to the sound of breath.",
     ("Hazrat Sultan Bahu", "Bahu")),
    ("Amir Khusrau", "Khusrau", "1253–1325", "Patiali; Delhi", "Chishti · Hindavi & Persian",
     "Poet-musician and disciple of Nizamuddin Auliya, honoured as the founder of qawwali; the Qawwal Bachchon "
     "ka Gharana traces its line to the boys he trained.", ("Hazrat Amir Khusro", "Amir Khusro")),
    (PERFORMER, None, None, "Karachi", "Qawwal Bachchon ka Gharana",
     "Brothers Fariduddin Ayaz and Abu Muhammad, Karachi qawwals of the 700-year-old Delhi gharana, taught by "
     "their father Munshi Raziuddin Ahmed Khan. They weave Kabir together with Rumi, Sachal Sarmast and "
     "Zaheen Shah.", ("Fariduddin Ayaz & Abu Mohammed", "Farid Ayaz & Abu Mohammed")),
)

WORK_STORY = (
    "A ghazal by Fana Nizami Kanpuri whose radif, 'rah gae' (were left behind), keeps a ledger of what love "
    "leaves: footprints, the curl in the beloved's hair, a pen held over an unwritten letter. Qawwals often sing "
    "it with two closing couplets whose authorship is uncertain."
)

# (roman, urdu, hindi, origin, gloss, resonance, roman aliases, urdu aliases)
MEHFIL_LEXEMES = (
    ("ism", "اسم", "इस्म", "Arabic", "name",
     "The name as distinct from the Named. Resting in the name is the fool's contentment.", (), ()),
    ("musamma", "مسمیٰ", "मुसम्मा", "Arabic", "the thing named; the Named",
     "What a name points to; in Sufi usage, God beyond every name.", (), ("مسمی",)),
    ("qaane", "قانع", "क़ाने", "Arabic", "content, satisfied",
     "Contentment as a trap: settling for the name instead of the Named.", ("kaane", "qane"), ()),
    ("keeli", "کیلی", "कीली", "Hindi", "pivot or axle-pin of a hand-mill",
     "The still centre the grindstones turn around; the grain that clings to it stays whole.", ("kili",), ()),
    ("gagri", "گگری", "गगरी", "Hindi", "small water pitcher",
     "The clay pot of received religion; when it breaks the water-carrier is free.", ("gagar", "gagariya"), ()),
    ("nafi-asbaat", "نفی اثبات", "नफ़ी अस्बात", "Arabic", "negation and affirmation",
     "The zikr of 'la ilaha' (no god) and 'illallah' (but God): the swing between No and Yes.",
     ("nafi isbat", "nafi astbat"), ()),
    ("manka", "منکا", "मनका", "Hindi", "bead of a rosary",
     "Kabir asks for the bead of the mind to be turned, not the wooden one.", (), ()),
    ("qatra", "قطرہ", "क़तरा", "Arabic", "drop",
     "The drop and the river: the self's apartness from the whole, and its return.", ("katra",), ()),
    ("bisraam", "بسرام", "बिसराम", "Hindi (Sanskrit viśrāma)", "rest, repose",
     "The rest found when the Ram one chanted begins to chant oneself.", ("bisram", "vishram"), ()),
)


def enrich_people(conn: Connection) -> None:
    for name, takhallus, lifespan, place, tradition, capsule, variants in PEOPLE:
        person_id = repo.ensure_person(conn, name, takhallus)
        conn.execute("""
            UPDATE person SET lifespan = coalesce(lifespan, ?), place = coalesce(place, ?),
                tradition = coalesce(tradition, ?), capsule = coalesce(capsule, ?),
                variants = CASE WHEN variants IN ('', '[]') THEN ? ELSE variants END
            WHERE id = ?
        """, (lifespan, place, tradition, capsule, json.dumps(list(variants), ensure_ascii=False), person_id))
    conn.execute("""
        UPDATE work SET story = coalesce(story, ?), source_url = coalesce(source_url, ?) WHERE id = ?
    """, (WORK_STORY, REKHTA_GHAZAL, str(uuid5(SEED_NAMESPACE, "work:ahl-e-dair-o-haram"))))


def seed_lexemes(conn: Connection, entries: Sequence[tuple]) -> None:
    for roman, urdu, hindi, origin, gloss, resonance, roman_aliases, urdu_aliases in entries:
        conn.execute("""
            INSERT INTO lexeme (id, headword_roman, headword_ur, headword_hi, origin, gloss, resonance)
            VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING
        """, (str(uuid5(SEED_NAMESPACE, f"lexeme:{roman}")), roman, urdu, hindi, origin, gloss, resonance))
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


# The Ybayv7RvCXg mehfil ---------------------------------------------------------------------------
# Verse text follows the Ajab Shahar lyric for song 204 (Devanagari and transliteration) and, where the
# lyric does not print a verse, the video's Hindi subtitles. Bayaan text follows the English subtitles.

MEHFIL_VIDEO_ID = "Ybayv7RvCXg"
MEHFIL_URL = YOUTUBE_WATCH + MEHFIL_VIDEO_ID
MEHFIL_TITLE = "'Maula Maula Laakh Pukaare' & 'Bhala Hua Mori Gagri Phooti' by Farid Ayaz & Abu Mohammed"
MEHFIL_DURATION_MS = 2_108_000
AJAB_SONG = ("Ajab Shahar · song 204 lyric", "https://ajabshahar.com/songs/details/204/Maula-Maula-Laakh-Pukaare-Bhala")
AJAB_VIDEO = ("Ajab Shahar – Kabir Project · Sanskriti Kendra, 2006", MEHFIL_URL)
SONG_TRANSLATION = "Homayra Ziad (Ajab Shahar)"
SUBTITLE_TRANSLATION = "Ajab Shahar subtitles"
MAULA_WORK = "maula-maula-laakh-pukaare"
GAGRI_WORK = "bhala-hua-mori-gagri-phooti"
MEHFIL_WORKS = {
    MAULA_WORK: (
        "Maula Maula Laakh Pukaare", "kalam", "ur", None, "-aaye",
        "Baba Zaheen Shah Taji's kalam on the gap between a name and the Named: chant 'water' and you still die "
        "of thirst; chant 'fire' and your lips stay cool. At Sanskriti Kendra in November 2006 Fareed Ayaz & Abu "
        "Muhammad open it with two quatrains on the end of words, sing its couplets out of printed order (water "
        "before fire), and braid it into Kabir's 'Bhala hua mori gagri phooti'.",
    ),
    GAGRI_WORK: (
        "Bhala Hua Mori Gagri Phooti", "pad", "hi", None, None,
        "Kabir's song of relief at loss: the clay pitcher of received religion shatters and the singer is free of "
        "hauling its water; in the antara the prayer beads scatter too. In this mehfil the pad carries dohas of "
        "the grindstone, the well and the potter's clay, girahs from Kamaal, Sultan Bahu and Bulleh Shah, and a "
        "return of 'Maula Maula', before it comes to rest in bisraam.",
    ),
}
ZAHEEN_RATIONALE = "Ajab Shahar prints this with Baba Zaheen Shah Taji's kalam."
AAMAD_RATIONALE = (
    "Ajab Shahar prints these opening quatrains with Baba Zaheen Shah Taji's kalam; "
    "their separate authorship is unverified."
)
KABIR_RATIONALE = "Ajab Shahar prints this doha within Kabir's song."

# key: language, (work, position, role) or None, readings, claims, (literal, author), motifs, commentary.
# A reading is (kind, source, hindi lines, roman lines); the last one listed becomes preferred.
MEHFIL_VERSES = {
    "aamad-lafz": (
        "ur", (MAULA_WORK, 1, "aamad"),
        (("published", AJAB_SONG, (
            "अब लफ्ज़-ओ-बयान सब खत्म हुए", "अब लफ्ज़-ओ-बयान का काम नहीं",
            "अब इश्क है खुद पैगाम अपना", "और इश्क का कुछ पैगाम नहीं",
        ), (
            "Ab lafz-o-bayaan sab khatm hue", "Ab lafz-o-bayaan ka kaam nahin",
            "Ab ishq hai khud paigaam apna", "Aur ishq ka kuchh paigaam nahin",
        )),),
        ((ZAHEEN, "traditional", AAMAD_RATIONALE, AJAB_SONG, "Opening quatrain"),),
        ("Now all words come to an end. Now there is no need for words. Now love is its own call, "
         "and love calls for nothing.", SONG_TRANSLATION),
        ("ism-o-musamma",), None,
    ),
    "aamad-shahid": (
        "ur", (MAULA_WORK, 2, "aamad"),
        (("published", AJAB_SONG, (
            "एक शाहिद-ए-मानी-ओ-सूरत के", "मिलने की तमन्ना सब को है",
            "मैं उसके ना मिलने पर हूं फ़िदा", "लेकिन यह मज़ाक-ए-आम नहीं",
        ), (
            "Ek shaahid-e-maani-o-soorat ke", "Milne ki tamanna sab ko hai",
            "Main uske na milne par hoon fida", "Lekin yeh mazaak-e-aam nahin",
        )),),
        ((ZAHEEN, "traditional", AAMAD_RATIONALE, AJAB_SONG, "Second quatrain"),),
        ("Everyone yearns to meet him, who sees both form and meaning. I sacrifice myself on the not-finding, "
         "but this is a special taste.", SONG_TRANSLATION),
        ("fana",), None,
    ),
    "maula": (
        "ur", (MAULA_WORK, 3, "refrain"),
        (
            ("performed", ("As sung at 4:40", MEHFIL_URL), (
                "मौला मौला लाख पुकारे, मौला हाथ ना आए", "लफ्ज़ों से हम बहल रहे हैं, माना हाथ ना आए",
            ), (
                "Maula maula laakh pukaare, maula haath na aaye", "Lafzon se hum behal rahe hain, maana haath na aaye",
            )),
            ("published", AJAB_SONG, (
                "मौला मौला लाख पुकारे, मौला हाथ ना आए", "लफ्ज़ों से हम खेल रहे हैं, माना हाथ ना आए",
            ), (
                "Maula maula laakh pukaare, maula haath na aaye", "Lafzon se hum khel rahe hain, maana haath na aaye",
            )),
        ),
        ((ZAHEEN, "supported", ZAHEEN_RATIONALE, AJAB_SONG, "Refrain"),),
        ("Calling out O Maula Maula! Maula still escapes us. We take apart and play with words, meaning still "
         "escapes us.", SONG_TRANSLATION),
        ("ism-o-musamma",), None,
    ),
    "shola": (
        "ur", (MAULA_WORK, 4, "body"),
        (("published", AJAB_SONG, (
            "शोला शोला रटते रटते, लब पर आंच ना आए", "इक चिंगारी लब पर रख लो, लब फ़ौरन जल जाए",
        ), (
            "Shola shola ratate ratate, lab par aanch na aaye", "Ik chingaari lab par rakh lo, lab fauran jal jaaye",
        )),),
        ((ZAHEEN, "supported", ZAHEEN_RATIONALE, AJAB_SONG, None),),
        ("Keep chanting Fire Fire – your lips don't feel the heat. Place one ember on your lips – then see how "
         "they burn!", SONG_TRANSLATION),
        ("ism-o-musamma",), None,
    ),
    "paani": (
        "ur", (MAULA_WORK, 5, "body"),
        (("published", AJAB_SONG, (
            "जो पानी के नाम को पानी जाने, यह नादानी है", "पानी पानी रटते रटते, प्यासा ही मर जाए",
        ), (
            "Jo paani ke naam ko paani jaane, yeh naadaani hai", "Paani paani ratate ratate, pyaasa hi mar jaaye",
        )),),
        ((ZAHEEN, "supported", ZAHEEN_RATIONALE, AJAB_SONG, None),),
        ("You're nothing but a fool, words won't slake your thirst. Keep chanting Water Water till you die of "
         "thirst!", SONG_TRANSLATION),
        ("ism-o-musamma",), None,
    ),
    "ism": (
        "ur", (MAULA_WORK, 6, "body"),
        (("published", AJAB_SONG, (
            "इस्म पे काने होने वाला और मुसम्मा खोने वाला", "काम ना करने वाला मूरख बस नाम से जी बहलाए",
        ), (
            "Ism pe qaane hone vaala aur musamma khone vaala", "Kaam na karne vaala moorakh bas naam se jee behlaaye",
        )),),
        ((ZAHEEN, "supported", ZAHEEN_RATIONALE, AJAB_SONG, None),),
        ("He who contents himself with names ends up losing the Named. The fool who puts in no effort must "
         "divert himself with names.", SONG_TRANSLATION),
        ("ism-o-musamma",), None,
    ),
    "maala-kahe": (
        "hi", None,
        (("published", AJAB_SONG, (
            "माला कहे है काठ की, कि तू का फेरत मोए", "मन का मनका फेर दे, सो तुरत मिला दूं तोए, कबीरा",
        ), (
            "Maala kahe hai kaathh ki, tu ka pherat mohe?", "Mann ka manka pher de, so turat mila dun tohe",
        )),),
        ((KABIR, "supported", "Ajab Shahar prints this doha, signed 'Kabira', at the close of the Maula Maula "
          "lyric.", AJAB_SONG, None),),
        ("The wooden prayer beads say – what are you spinning me for? Spin the golden beads of your heart, "
         "Kabir, and you'll meet Him in a flash!", SONG_TRANSLATION),
        ("maala",), None,
    ),
    "masjid-dhaa-de": (
        "pa", None,
        (
            ("performed", AJAB_VIDEO, ("मस्जिद ढा दे, मंदिर ढा दे, ढा दे जो कुछ ढेन्दा",),
             ("Masjid dhaa de, mandir dhaa de, dhaa de jo kuchh dhenda",)),
            ("published", ("Punjabi oral tradition · commonly printed couplet", None), (
                "मस्जिद ढा दे, मंदिर ढा दे, ढा दे जो कुछ ढेन्दा", "पर किसी दा दिल ना ढावीं, रब दिलां विच रहन्दा",
            ), (
                "Masjid dhaa de, mandir dhaa de, dhaa de jo kuchh dhenda",
                "Par kisi da dil na dhaavin, Rabb dilaan vich rehnda",
            )),
        ),
        ((BULLEH, "traditional", "Popularly attributed to Bulleh Shah. The couplet circulates orally and its place "
          "in his canon is uncertain. Only the first line is sung here.", None, None),),
        ("Demolish the mosque, destroy the temple, raze all that can be razed, but do not break anyone's heart, "
         "for the Lord lives in hearts.", None),
        ("dil", "dair-o-haram"), None,
    ),
    "gagri": (
        "hi", (GAGRI_WORK, 1, "refrain"),
        (("published", AJAB_SONG, (
            "भला हुआ मोरी गगरी फूटी", "मैं पनिया भरन से छूटी रे", "मोरे सर से टली बला",
        ), (
            "Bhala hua mori gagri phooti", "Main paniya bharan se chhooti re", "More sar se tali bala",
        )),),
        ((KABIR, "supported", "Ajab Shahar prints this as Kabir's song.", AJAB_SONG, "Refrain"),),
        ("It's just as well, my pitcher shattered – I'm free of all that hauling water! The burden on my head "
         "is gone.", SONG_TRANSLATION),
        ("ism-o-musamma",), None,
    ),
    "chalti-chaaki": (
        "hi", (GAGRI_WORK, 2, "doha"),
        (("published", AJAB_SONG, (
            "चलती चाकी देख कर, दिया कबीरा रोये", "दो पाटन के बीच में, साबत बचा ना कोय",
        ), (
            "Chalti chaaki dekh kar, diya Kabira roye", "Do paatan ke beech mein, saabat bacha na koy",
        )),),
        ((KABIR, "supported", KABIR_RATIONALE, AJAB_SONG, None),),
        ("Seeing the grinding grind-stone, Kabira starts to weep. Between these mighty slabs, Oh! who can escape "
         "unbroken?", SONG_TRANSLATION),
        ("dard",), None,
    ),
    "keeli": (
        "hi", None,
        (("published", AJAB_SONG, (
            "चाकी चाकी सब कहें, कीली कहे ना कोय", "जो कीली से लाग रहे, वाको बाल ना बीका होय",
        ), (
            "Chaaki chaaki sab kahein, keeli kahe na koy", "Jo keeli se laag rahe, vaako baal na beeka hoy",
        )),),
        (
            (KAMAAL, "traditional", "Farid Ayaz credits this answer to Kabir's son Kamaal Das on stage at 16:19, "
             "though Ajab Shahar prints it within Kabir's song.", AJAB_VIDEO, "16:19"),
            (KABIR, "disputed", "Printed within Kabir's song by Ajab Shahar; the performer credits Kamaal.",
             AJAB_SONG, None),
        ),
        ("They all whine about the daily grind. No one mentions the pivot. The one who clasps the pivot, Kabira, "
         "will be the unbroken one!", SONG_TRANSLATION),
        ("jawab",), None,
    ),
    "har-mare": (
        "hi", (GAGRI_WORK, 3, "doha"),
        (("performed", AJAB_VIDEO, (
            "हर मारे तो हम मारे, और हमरी मरे बला", "साँचे गुरु का बालका मरे ना मारा जाय",
        ), (
            "Har maare to ham maare, aur hamri mare bala", "Saanche guru ka baalka mare na maara jaay",
        )),),
        ((KABIR, "traditional", "Sung inside Kabir's song; the Ajab Shahar lyric does not print this doha.",
          AJAB_VIDEO, "18:34"),),
        ("I die, when my Lord dies, and with him die my woes! But the true word of the Guru never dies with "
         "death!", SUBTITLE_TRANSLATION),
        ("fana",), None,
    ),
    "raam-naam": (
        "hi", (GAGRI_WORK, 4, "doha"),
        (("published", AJAB_SONG, (
            "राम नाम की खूंटी गाड़ी सूरज ताना तंता", "चढ़ते उतरते दम की ख़बर ले, फ़िर नहीं आना बनता",
        ), (
            "Raam naam ki khoonti gaadi sooraj taana tanta", "Chadhhte utarte dam ki khabar le, phir nahin aana banta",
        )),),
        ((KABIR, "supported", KABIR_RATIONALE, AJAB_SONG, None),),
        ("Erect the loom of Ram's Name, the sun its fibres, threads. Rising, setting – be aware of your breath – "
         "you won't be coming back again, Kabira!", SONG_TRANSLATION),
        ("chadar",), None,
    ),
    "kuaan": (
        "hi", (GAGRI_WORK, 5, "doha"),
        (("published", AJAB_SONG, (
            "कबीरा कुआँ एक है, पानी भरें अनेक", "भांडे ही में भेद है, पानी सब में एक",
        ), (
            "Kabira kuaan ek hai, paani bharen anek", "Bhande hi mein bhed hai, paani sab mein ek",
        )),),
        ((KABIR, "supported", KABIR_RATIONALE, AJAB_SONG, None),),
        ("A single well, Kabira – and water-bearers many! Pots of every shape and size, but the water always "
         "One.", SONG_TRANSLATION),
        ("wahdat",), None,
    ),
    "alif-allah": (
        "pa", None,
        (("published", AJAB_SONG, (
            "अलिफ़ अल्लाह चंबे दी बूटी", "मेरे मुरशिद मन विच लाई — हू",
            "नफ़ी अस्बात दा पानी मिलेया", "हर रगे हरजाई — हू",
            "अंदर बूटी मुश्क़ मचाया", "ते जान फुलन ते आई — हू",
            "जीवें मुरशिद-ए-कामिल बाहू", "जे बूटी मन लाई — हू",
        ), (
            "Alif Allah chambe di booti", "Mere murshid man vich laai — hu",
            "Nafi asbaat da paani mileya", "Har rage harjaai — hu",
            "Andar booti mushq machaaya", "Te jaan phulan te aai — hu",
            "Jeeven murshid-e-kaamil Bahu", "Je booti man laai — hu",
        )),),
        ((BAHU, "supported", "Ajab Shahar prints these abyat as Hazrat Sultan Bahu's.", AJAB_SONG, None),),
        ("Alif Allah, the Chamba plant, the Guide sowed in my heart – Hu! Nourished by the waters of No-Yes, in "
         "every vein, everywhere – Hu! Its fragrance danced within me and life swelled into bloom – Hu! May my "
         "Perfect Guide live on, says Bahu, who sowed this plant in me – Hu!", SONG_TRANSLATION),
        ("murshid",), None,
    ),
    "maala-tooti": (
        "hi", (GAGRI_WORK, 6, "antara"),
        (("published", AJAB_SONG, (
            "भला हुआ मेरी माला टूटी", "मैं राम भजन से छूटी रे", "मोरे सर से टली बला",
        ), (
            "Bhala hua meri maala tooti", "Main Raam bhajan se chhooti re", "More sar se tali bala",
        )),),
        ((KABIR, "supported", KABIR_RATIONALE, AJAB_SONG, None),),
        ("It's just as well, my prayer beads scattered – I'm free of all that holy chatter! The burden on my "
         "head is gone.", SONG_TRANSLATION),
        ("maala",), None,
    ),
    "kiski-pooja": (
        "hi", (GAGRI_WORK, 7, "antara"),
        (("published", AJAB_SONG, (
            "करें हम किसकी पूजा? मोरी माला टूटी", "मोहे देओ बधाई, मोरी माला टूटी",
        ), (
            "Karen ham kiski pooja? Mori maala tooti", "Mohe deo badhaayi, mori maala tooti",
        )),),
        ((KABIR, "supported", KABIR_RATIONALE, AJAB_SONG, None),),
        ("Who should we worship? My prayer beads scattered! Congratulate me – my prayer beads scattered!",
         SONG_TRANSLATION),
        ("maala",), None,
    ),
    "na-kuchh-dekha": (
        "hi", (GAGRI_WORK, 8, "antara"),
        (("published", AJAB_SONG, (
            "ना कुछ देखा राम भजन में, ना कुछ पोथी में", "मोरी माला टूटी",
        ), (
            "Na kuchh dekha Raam bhajan mein, na kuchh pothi mein", "Mori maala tooti",
        )),),
        ((KABIR, "supported", KABIR_RATIONALE, AJAB_SONG, None),),
        ("I saw nothing in chanting Ram, I saw nothing in books. My prayer beads scattered!", SONG_TRANSLATION),
        ("maala", "ilm"), None,
    ),
    "ilmon-bas": (
        "pa", None,
        (
            ("performed", AJAB_VIDEO, ("इल्मो बस करिए…",), ("Ilmo bas kariye…",)),
            ("published", ("Bulleh Shah · kafi 'Ilmon bas karin o yaar'", None), (
                "इल्मों बस करीं ओ यार", "इको अलिफ़ तेरे दरकार",
            ), (
                "Ilmon bas karin o yaar", "Ikko alif tere darkaar",
            )),
        ),
        ((BULLEH, "accepted", "The opening of Bulleh Shah's kafi 'Ilmon bas karin o yaar'. Only its first words "
          "are sung here, as a girah.", None, "Kafi, opening couplet"),),
        ("Enough of learning, my friend; you need only the one Alif.", None),
        ("ilm",), None,
    ),
    "qatra": (
        "ur", None,
        (("published", AJAB_SONG, (
            "अगर क़तरा ना दरिया से जुदा होता तो क्या होता?", "वही होता जो है, इसके सिवा होता तो क्या होता?",
            "ना होने पर तो दुनिया की निगाहें खा गयीं धोखा", "जो तेरे मां सिवा कोई ख़ुदा होता तो क्या होता?",
            "जो यूं होता तो क्या होता, जो यूं होता तो क्या होता?",
        ), (
            "Agar qatra na dariya se juda hota to kya hota?", "Vahi hota jo hai, iske siva hota to kya hota?",
            "Na hone par to duniya ki nigaahen kha gayin dhokha", "Jo tere maan siva koi khuda hota to kya hota?",
            "Jo yun hota to kya hota, jo yun hota to kya hota?",
        )),),
        (),
        ("If the drop was not separate from the ocean, what would it be? It would be what it is! If it were "
         "other than this, what would it be? The eyes of the world have been fooled by this not-being. If there "
         "were another God besides You, what would It be? If it were this way, then what would it be? If it were "
         "that way, then what would it be?", SONG_TRANSLATION),
        ("wahdat", "fana"),
        "Attribution open. Ajab Shahar prints this girah inside Kabir's song, but its Urdu ghazal diction and "
        "wahdat-ul-wujud image of the drop and the river do not read as Kabir. No poet is credited until a "
        "source is found.",
    ),
    "maati": (
        "hi", (GAGRI_WORK, 9, "doha"),
        (("published", AJAB_SONG, (
            "माटी कहे कुम्हार से, तू क्या रुंदत मोय?", "इक दिन ऐसा आएगा, मैं रौंदूंगी तोय",
        ), (
            "Maati kahe kumhaar se, tu kya rundat moy?", "Ik din aisa aaegaa, main raundoongi toy",
        )),),
        ((KABIR, "supported", KABIR_RATIONALE, AJAB_SONG, None),),
        ("Clay said to the potter: you may knead me, true. But a day shall surely come when I'll be kneading "
         "you!", SONG_TRANSLATION),
        ("fana",), None,
    ),
    "maala-japun": (
        "hi", (GAGRI_WORK, 10, "doha"),
        (("published", AJAB_SONG, (
            "माला जपूं ना कर जपूं, मुख से कहूं ना राम", "राम हमारा हमें जपे रे, हम पायो बिसराम",
        ), (
            "Maala japun na kar japun, mukh se kahun na Raam", "Raam hamaara hamen jape re, ham paayo bisraam",
        )),),
        ((KABIR, "supported", KABIR_RATIONALE, AJAB_SONG, None),),
        ("I don't read beads, I don't read kar. My lips won't utter \"Ram\". My Ram recites me, I have found "
         "peace, Kabira!", SONG_TRANSLATION),
        ("maala", "ism-o-musamma"), None,
    ),
}

AAMAD = "Aamad · Ab lafz-o-bayaan"
MAULA = "Maula Maula Laakh Pukaare"
BRIDGE = "Bridge · Mann ka manka"
GAGRI = "Bhala Hua Mori Gagri Phooti"
ALIF = "Sultan Bahu · Alif Allah"
MAALA = "Mori Maala Tooti"
MAATI = "Maati, maala, bisraam"
RETURN = "Return · Bhala hua mori gagri phooti"

# (verse, reading kind or None for preferred, start, role, movement, sung lines, note, bayaan, bayaan at, callback)
MEHFIL_OCCURRENCES = (
    ("aamad-lafz", None, "0:01", "base", AAMAD, None, None,
     "How? … But these too are words! This too is sound.", "0:27", None),
    ("aamad-shahid", None, "1:23", "base", AAMAD, None, None,
     "When two people love one another, even if they cannot see their beloved, they at least think about them. "
     "They see them with their mind's eye. And that too is an insult to Love! Because love is not the body.",
     "1:30", None),
    ("maula", "published", "2:30", "base", MAULA, None, None,
     "That figure, that person, who cannot be captured by our minds, our thoughts, words or even their meanings! "
     "Then how can we grasp that person?", "3:27", None),
    ("maula", "performed", "4:40", "improv", MAULA, None,
     "Sung variant: 'behal rahe hain' (are beguiled by words) for the printed 'khel rahe hain' (play with words).",
     "How are words luring us? Water…", "4:56", None),
    ("paani", None, "5:02", "base", MAULA, None, "Sung before the fire couplet, reversing the printed order.",
     "This is a great example. It needs some unpacking. The poet says, to think of the word 'water' as water "
     "itself… Can Raam be contained in the name 'Raam'? Can Allah or Maula be contained in their names?",
     "5:33", None),
    ("shola", None, "7:48", "base", MAULA, None, None,
     "'Water' is a symbol. It is not the thing itself. So is 'Fire'. The word Fire has no existence or body in "
     "itself. … If you are surrounded by fire, chanting the name of Water will not snuff out the fire. But an "
     "ember or even a spark of fire is enough to burn you. So even a glimpse of the truth, a small glimmer is "
     "enough.", "8:10", None),
    ("ism", None, "9:38", "base", MAULA, None, None,
     "He who believes in mere words and names, who is content looking at just photographs of things. If one is "
     "preoccupied with names, its reality will remain elusive.", "9:44", None),
    ("maala-kahe", None, "10:57", "girah", BRIDGE, None, None,
     "He turns prayer beads day and night. Raam, Raam, Raam, Raam! Allah, Allah, Allah, Allah! It's futile to "
     "turn mere prayer beads.", "11:11", None),
    ("masjid-dhaa-de", "performed", "12:03", "girah", BRIDGE, 1,
     "A one-line girah between repetitions of 'Mann ka manka pher de'. The completing line comes from the "
     "commonly printed couplet.", None, None, None),
    ("gagri", None, "12:24", "base", GAGRI, None, None,
     "Kabir says… It's good that my pot broke. That pot made out of religion's mud, containing the water of "
     "thoughts, ideologies. Raam, Lakshman, Allah, or Maula!", "13:42", None),
    ("chalti-chaaki", None, "14:39", "base", GAGRI, None, "Introduced at 14:30: 'Kabir Das says…'", None, None, None),
    ("keeli", None, "16:15", "girah", GAGRI, None,
     "Introduced as the answer of Kabir's son Kamaal Das, of whom Kabir said, 'Half a seeker Kabir, Kamaal the "
     "complete one.' Sung from 16:34.",
     "The woes of living (birth, death, food, sorrows, and tears) are common to all. But why are we not aware of "
     "our core essence? Kamaal gives the image of a grinder, where the grains away from the central pivot are "
     "ground to dust. They cannot escape the grindstones. But a grain which sticks to the centre with love, "
     "wisdom, and devotion remains unbroken.", "17:32", None),
    ("har-mare", None, "18:34", "base", GAGRI, None, None,
     "It's not enough to merely listen to Kabir Das. Kabir Das is not for passing time, or for "
     "qawwali-entertainment. Kabir Das is a thought-process. … 'Har', the one and only Creator. Only if He "
     "dies, can we die. … Because we are made of his wisdom, we too are immortals!", "19:30", None),
    ("raam-naam", None, "21:05", "base", GAGRI, None, None, None, None, None),
    ("kuaan", None, "22:24", "base", GAGRI, None, None,
     "Try and look at this verse the way I look at it. A single well, Kabira, or Kabira, a single well! Kabira "
     "is a well, and everybody draws water from there. Kabir is a well in himself: a well of wisdom, guidance, "
     "and thought.", "22:58", None),
    ("alif-allah", None, "24:41", "girah", ALIF, None,
     "Introduced at 24:07 with Kabir Das, Khwaja Ghulam Fareed, Sultan Bahu, Bhikha and Guru Nanak as pillars "
     "of wisdom. At 25:38, on nafi-asbaat: 'To be, or not to be. The whole universe swings between Yes and No.'",
     "Musk is born inside a deer. But the deer himself is unaware of that scent. The deer wanders in the forest "
     "looking for that scent. He is unaware that the scent is coming from within.", "26:46", None),
    ("maala-tooti", None, "27:51", "base", MAALA, None, None,
     "All that needs to break, is this string. These are all symbols. To reach the Truth, we have to break "
     "these symbols.", "28:37", None),
    ("kiski-pooja", None, "28:54", "base", MAALA, None, None, None, None, None),
    ("maula", "published", "29:52", "repetition", MAALA, 1,
     "The Maula refrain returns inside 'Mori maala tooti': 'to kya hua?' (so what?).", None, None, MAULA_WORK),
    ("na-kuchh-dekha", None, "30:18", "base", MAALA, None, None, None, None, None),
    ("ilmon-bas", "performed", "30:45", "girah", MAALA, 1, "Only the opening words of the kafi are sung.",
     "A saying in Arabic goes: 'Al-ilm-o-hijaab-ul-akbar', knowledge is the greatest veil. Knowing is a veil. "
     "Knowing is the greatest ignorance.", "30:48", None),
    ("qatra", None, "31:09", "girah", MAALA, None,
     "Attribution open: printed by Ajab Shahar within Kabir's song, in Urdu ghazal diction.",
     "Because that realm is unseen. It cannot be seen with eyes. These ears cannot listen to it. It demands a "
     "different kind of eyes, and ears.", "31:33", None),
    ("maati", None, "32:10", "base", MAATI, None, None, "This clay around us. Our body is clay too.", "32:16", None),
    ("maala-japun", None, "32:41", "base", MAATI, None, None,
     "I no longer feel the need to utter his 'Name'. 'Kar' is a stage beyond chanting. 'Na-Raam' or not-Raam: "
     "negation of Raam itself. And then what happens? My Raam recites me.", "33:53", None),
    ("gagri", None, "34:40", "repetition", RETURN, None, None, None, None, None),
)


def mehfil_id(kind: str, key: str) -> str:
    return str(uuid5(SEED_NAMESPACE, f"mehfil:{MEHFIL_VIDEO_ID}:{kind}:{key}"))


def clock_ms(value: str | None) -> int | None:
    if value is None:
        return None
    minutes, seconds = value.split(":")
    return (int(minutes) * 60 + int(seconds)) * 1000


def seed_mehfil_works(conn: Connection) -> dict[str, str]:
    ids = {}
    for key, (title, form, language, radif, qafiya, story) in MEHFIL_WORKS.items():
        ids[key] = mehfil_id("work", key)
        conn.execute("""
            INSERT INTO work (id, title, form, language, radif, qafiya_family, story, source_url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO NOTHING
        """, (ids[key], title, form, language, radif, qafiya, story, AJAB_SONG[1]))
    return ids


def seed_mehfil_verse(conn: Connection, key: str, works: dict[str, str]) -> bool:
    language, placement, readings, claims, literal, motifs, commentary = MEHFIL_VERSES[key]
    verse_id = mehfil_id("verse", key)
    if conn.execute("SELECT 1 FROM verse WHERE id = ?", (verse_id,)).fetchone():
        return False
    count = len(readings[-1][3])
    kind = "misra" if count == 1 else "sher" if count == 2 else "stanza"
    partial = len({len(reading[3]) for reading in readings}) > 1
    conn.execute("INSERT INTO verse (id, kind, completeness, language) VALUES (?, ?, ?, ?)",
                 (verse_id, kind, "partial" if partial else "complete", language))
    source_id = None
    for reading_kind, (title, url), hindi, roman in readings:
        source_id = repo.ensure_source(conn, title, url)
        add_reading(conn, verse_id, ReadingInput(
            kind=reading_kind, hindi_lines=list(hindi), roman_lines=list(roman), make_preferred=True,
        ), source_id)
    if placement:
        work_key, position, role = placement
        repo.place_verse(conn, works[work_key], verse_id, position, role, source_id)
    for person, status, rationale, source, locator in claims:
        source_id = repo.ensure_source(conn, *source) if source else None
        repo.add_claim(conn, verse_id, person, status, rationale, source_id, locator=locator)
    repo.add_interpretation(conn, verse_id, "literal", *literal)
    if commentary:
        repo.add_interpretation(conn, verse_id, "commentary", commentary, None)
    for label in motifs:
        repo.attach_motif(conn, verse_id, *repo.motif_slug(label))
    return True


def seed_mehfil_recording(conn: Connection, works: dict[str, str]) -> None:
    performer_id = repo.ensure_person(conn, PERFORMER)
    notes = (
        "Kabir Project recording for Ajab Shahar. Song translation: Homayra Ziad. Conversation translation: "
        "Prashant Parvataneni. Bayaan text follows the English subtitles."
    )
    recording_id = repo.recording_for_url(conn, MEHFIL_URL, PERFORMER)
    if recording_id is None:
        performance_id, recording_id = mehfil_id("performance", "1"), mehfil_id("recording", "1")
        conn.execute("""
            INSERT INTO performance (id, performer_id, title, date, venue, notes) VALUES (?, ?, ?, ?, ?, ?)
        """, (performance_id, performer_id, "Maula Maula Laakh Pukaare & Bhala Hua Mori Gagri Phooti", "2006-11",
              "Sanskriti Kendra, New Delhi", notes))
        conn.execute("""
            INSERT INTO recording (id, performance_id, title, url, provider, external_id, duration_ms)
            VALUES (?, ?, ?, ?, 'youtube', ?, ?)
        """, (recording_id, performance_id, MEHFIL_TITLE, MEHFIL_URL, MEHFIL_VIDEO_ID, MEHFIL_DURATION_MS))
    else:
        # The video was imported before; fill in metadata and merge alias performer names cleanly.
        perf_title = "Maula Maula Laakh Pukaare & Bhala Hua Mori Gagri Phooti"
        perf_row = conn.execute("""
            SELECT p.id, p.title, p.performer_id, per.name AS performer_name, r.title AS rec_title
            FROM recording r JOIN performance p ON p.id = r.performance_id JOIN person per ON per.id = p.performer_id
            WHERE r.id = ?
        """, (recording_id,)).fetchone()
        if perf_row:
            performer_aliases = {PERFORMER.casefold()}
            for entry in PEOPLE:
                if entry[0] == PERFORMER:
                    performer_aliases.update(v.casefold() for v in entry[6])
            cur_name = (perf_row["performer_name"] or "").strip()
            new_perf_id = performer_id if cur_name.casefold() in performer_aliases else perf_row["performer_id"]
            new_perf_title = perf_title if not (perf_row["title"] or "").strip() or perf_row["title"].strip().casefold() == cur_name.casefold() else perf_row["title"]
            new_rec_title = MEHFIL_TITLE if not (perf_row["rec_title"] or "").strip() or perf_row["rec_title"].strip().casefold() == cur_name.casefold() else perf_row["rec_title"]
            conn.execute("""
                UPDATE performance
                SET performer_id = ?, title = ?, date = coalesce(date, ?), venue = coalesce(venue, ?), notes = coalesce(notes, ?)
                WHERE id = ?
            """, (new_perf_id, new_perf_title, "2006-11", "Sanskriti Kendra, New Delhi", notes, perf_row["id"]))
            conn.execute("UPDATE recording SET title = ?, duration_ms = coalesce(duration_ms, ?) WHERE id = ?",
                         (new_rec_title, MEHFIL_DURATION_MS, recording_id))
    if conn.execute("SELECT 1 FROM occurrence WHERE id = ?", (mehfil_id("occurrence", "1"),)).fetchone():
        return
    # Detach only positively identified raw full-video subtitle dumps (unplaced, unattributed, unannotated,
    # unbookmarked, role='base', >=50 lines); keep the verse itself and preserve any real girahs/notes.
    mehfil_verse_ids = {mehfil_id("verse", v[0]) for v in MEHFIL_VERSES}
    for occ in conn.execute(
        "SELECT id, verse_id, reading_id, role, note, bayaan, movement FROM occurrence WHERE recording_id = ?",
        (recording_id,),
    ).fetchall():
        if occ["verse_id"] in mehfil_verse_ids:
            continue
        if occ["role"] != "base" or occ["note"] or occ["bayaan"] or occ["movement"]:
            continue
        has_work = conn.execute("SELECT 1 FROM work_verse WHERE verse_id = ? LIMIT 1", (occ["verse_id"],)).fetchone()
        has_claim = conn.execute("SELECT 1 FROM claim WHERE verse_id = ? LIMIT 1", (occ["verse_id"],)).fetchone()
        has_bookmark = conn.execute("SELECT 1 FROM bookmark WHERE occurrence_id = ? LIMIT 1", (occ["id"],)).fetchone()
        line_count = conn.execute(
            "SELECT coalesce(max(line_no), 0) FROM reading_line WHERE reading_id = coalesce(?, (SELECT preferred_reading_id FROM verse WHERE id = ?))",
            (occ["reading_id"], occ["verse_id"]),
        ).fetchone()[0]
        if not has_work and not has_claim and not has_bookmark and line_count >= 50:
            conn.execute("DELETE FROM occurrence WHERE id = ?", (occ["id"],))
    offset = conn.execute("SELECT coalesce(max(seq), 0) FROM occurrence WHERE recording_id = ?",
                          (recording_id,)).fetchone()[0]
    starts = [clock_ms(entry[2]) for entry in MEHFIL_OCCURRENCES] + [MEHFIL_DURATION_MS]
    for index, (key, reading_kind, start, role, movement, sung, note, bayaan, bayaan_at, callback) in enumerate(
        MEHFIL_OCCURRENCES, start=1,
    ):
        verse_id = mehfil_id("verse", key)
        reading_id = conn.execute("""
            SELECT reading.id FROM reading JOIN verse ON verse.id = reading.verse_id WHERE verse.id = ?
            ORDER BY CASE WHEN ? IS NULL THEN reading.id != verse.preferred_reading_id ELSE reading.kind != ? END,
                     reading.rowid LIMIT 1
        """, (verse_id, reading_kind, reading_kind)).fetchone()[0]
        conn.execute("""
            INSERT INTO occurrence (id, recording_id, verse_id, reading_id, start_ms, end_ms, role, seq, note,
                                    bayaan, bayaan_ms, movement, sung_lines, callback_work_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (mehfil_id("occurrence", str(index)), recording_id, verse_id, reading_id, starts[index - 1],
              starts[index], role, offset + index, note, bayaan, clock_ms(bayaan_at), movement, sung,
              works[callback] if callback else None))


def seed_mehfil(conn: Connection) -> int:
    seed_lexemes(conn, MEHFIL_LEXEMES)
    works = seed_mehfil_works(conn)
    added = sum(seed_mehfil_verse(conn, key, works) for key in MEHFIL_VERSES)
    seed_mehfil_recording(conn, works)
    return added
