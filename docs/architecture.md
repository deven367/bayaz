# Bayāz (بیاض) — Architecture & Product Design Blueprint

> *Designed by Astra 6.3 (`xhigh`), synthesized by Neon.*
>
> **Core thesis:** Remember three things independently — **what the poet wrote**, **what the singer sang**, and **what it meant to you when you heard it**.

---

## 1. Literary & Performance Data Model

A ghazal has a **literary order**, a qawwali has a **performance order**, and your Bayāz has an **emotional order**. Separating them keeps every *girah*, stage variant, and live recording clean.

| Entity | Key Fields | Role |
| :--- | :--- | :--- |
| `work` | `id`, `title`, `form`, `language`, `radif`, `qafiya_family`, `behr` | A ghazal, nazm, kaafi, or kalam |
| `verse` | `id`, `kind`, `preferred_reading_id`, `completeness` | Atomic unit: a *sher*, *misra*, stanza, or fragment |
| `work_verse` | `work_id`, `verse_id`, `position`, `role` (`matla`, `maqta`, …), `source` | Literary placement inside a work |
| `reading` | `id`, `verse_id`, `kind` (`published`, `performed`, `remembered`, `editorial`), `source`, `revision` | A specific textual version of the verse |
| `reading_line` | `reading_id`, `line_no`, `script` (`ur`, `roman`, `hi`, `fa`), `text` | Script representations of a reading |
| `performance` | `id`, `title`, `date`, `venue`, `notes` | A musical rendition / concert |
| `recording` | `id`, `performance_id`, `provider`, `external_id`, `duration_ms`, `fingerprint` | Specific upload or audio file (timestamps live here, since uploads have different cuts) |
| `occurrence` | `recording_id`, `verse_id`, `reading_id`, `start_ms`, `end_ms`, `role` (`base`, `girah`, `repetition`, `improv`), `seq`, `parent_occurrence_id` | Where and how a verse appeared in a recording |
| `bookmark` | `occurrence_id`, `anchor_ms`, `clip_start_ms`, `clip_end_ms`, `note`, `dil` | The exact moment you want to return to |
| `person` | `id`, `name`, `variants`, `takhallus` | Poets, performers, commentators |

### Attribution as a Claim with Evidence
Never hardcode a single `poet_id` on a verse. Model attribution with `source`, `claim` (`suggested | supported | accepted | disputed | rejected`), and `claim_evidence` (`supporting | contradicting`, exact locator).
- Example: Rekhta's attribution of *Ahl-e-Dair-o-Haram* to **Fana Nizami Kanpuri** can coexist visibly alongside a conflicting YouTube upload credit to **Fana Bulandshahri** without merging poets who share a *takhallus*.

### Textual Variants ("As Sung / As Published")
- Changing wording creates a new `reading`; changing script adds a `reading_line` on the same `reading`.
- A UI toggle (**As sung / As published**) highlights word-level differences across qawwals while keeping every original transcription intact.

---

## 2. Lughat (Lexicon) & Metaphor Graph

Separate five distinct layers so poetry is never reduced to rigid allegories:
1. **Lexeme** (आईना / `ā.īna` / آئینہ)
2. **Sense** (mirror, reflecting surface — keeping homographs like *dair* "temple" vs. *der* "delay" distinct)
3. **Word Occurrence** (specific span inside a reading)
4. **Motif** (reflection, self-knowledge, dissolution of identity)
5. **Interpretation** (independent typed notes: `literal`, `majazi`, `haqiqi`, `personal`, `commentary` — preserving your older notes so you can see how your reading evolved)

Typed `motif_edge` relations (`dair` *contrasted with* `haram`, `rind` *contrasted with* `wā'iz`, `fanā` *paired with* `baqā`, `ā.īna` *evokes* `self-recognition`) are interpretive hints, never forced auto-tags.

**Low-friction annotation loop:** On verse approval, auto-match known lexemes longest-first, make matched words tappable, suggest ≤ 3 motif links for one-tap accept/dismiss. Every word page becomes a **personal concordance** across your collected poets.

---

## 3. Phonetic Roman Urdu & Cross-Script Search

Store original text intact and index three representations per reading: **Literal**, **Normalized**, and **Phonetic**.

| Example Variants | Phonetic Key |
| :--- | :--- |
| `dair`, `der` | `der` |
| `diwane`, `deewane`, `dīvāne` | `diwane` |
| `qadam`, `kadam` | `kadam` |
| `khwaja`, `khaja`, `khvāja` | `khaja` |
| `ishq`, `ishk` | `ishk` |
| `aaina`, `aina`, `ā.īna` | `aina` |

- **Cross-script handling:** Normalize Arabic/Urdu variants (`ي/ی`, `ك/ک`) and strip optional diacritics/tatweel in search copies, while preserving meaningful distinctions (`ے/ی`, `ھ/ہ`). Index izafat compounds both split and joined (`ahl-e-dair-o-haram`), with izafat/conjunctions weighted low.
- **Two-stage retrieval:** SQLite **FTS5** (token + trigram index, plus prefix fallback for < 3-char tokens) → Python reranker (`100` exact phrase, `85` normalized, `70` ordered phonetic, `60` cross-script lexeme, `40` approximate token, `+5` favorite).
- **Acceptance test:** `der haram`, `dair o haram`, and `دیر و حرم` all return the same verse with the matching reading highlighted.

---

## 4. Sub-15-Second Capture & Safe LLM Enrichment

- **Inside Bayāz:** Tap **Dil** / desktop hotkey (`0–2s`) → saves recording ID + anchor timestamp (`t`) + editable 45s clip (`t-30s` to `t+15s`) (`2–4s`) → optional voice memo (`4–10s`) → keep listening.
- **From YouTube:** Share-at-timestamp to the PWA share target (parsing `t=860`, `t=14m20s`, `start=860`), with a quick paste-link + 4-digit `1420` fallback where browser share-target isn't supported.
- **Async Enrichment + Strict Trust Boundary:** Every capture lands in `inbox_item` (even unresolved captures stay playable forever). An async worker writes **only** to `proposal` and `proposal_evidence` tables — requiring structured output + verified source locators, never inventing missing *misras*, and never trusting LLM confidence for attribution.
- **4-choice review card:** **Same sher** · **New reading** · **New sher** · **Keep unresolved**.

---

## 5. Living Resurfacing Engine (Anti-Anki)

No streaks, no review-backlog guilt. Home screen = **one sher, generous space, and a way to hear it**.

### Daily Stable Selection Formula
Generated once per local day from five `[0, 1]` signals:
- **35% Time away:** `1 − exp(−days_since_meaningful_visit / 45)` *(only opening, listening, or annotating resets the clock)*
- **25% Dil:** explicit affection + capped replay/annotation signals
- **15% Waqt & Kaifiyat:** local time of day + optional mood
- **15% Connection:** shared motif, contrast, or literary edge to recent favorites
- **10% Season:** personal anniversary or curated occasion

**Pool rotation:** `50%` familiar (weighted) · `25%` forgotten (bottom fifth) · `15%` motif/poet discovery · `10%` recent (last 14 days). Enforces a 7-day display cooldown, avoids repeating yesterday's poet, and reserves **one day/week for the oldest neglected verse**.

### Three Rituals + Two Discovery Walks
1. ***Subah* (Morning):** Stable daily verse in your terminal greeting / desktop widget (`bayaz today` / Waybar) with one command to play.
2. ***Shaam* (Evening):** The mobile card shows Devanagari, Roman transliteration and English meaning when available. A saved switch reveals Urdu script. The listening prompt asks *"What did you hear in it this time?"* (hiding your past note until after you reflect).
3. ***Mehfil* (Listening Sequence):** Auto-curated 5–10 min sequence of bookmarked climaxes (favorite → related poet → contrast → **"One sher, four voices"** → neglected gem). Seamless crossfades for local recordings; compliant IFrame player for YouTube.
4. **Motif Walk & *Mushaira*:** Walk typed motif edges (*dair-o-haram* → *rind/wā'iz* → *mai* → *sāqī*) with visible transition reasons, or chain distinct works sharing a *radif* (and optionally *qafiya*/*behr*).

---

## 6. Recommended System Architecture

| Layer | Choice | Why |
| :--- | :--- | :--- |
| Host | Always-on Linux / Omarchy box | Private, local-first, zero SaaS lock-in |
| Backend | Python (`uv`) + FastAPI + Pydantic | Fast iteration for phonetic search, enrichment worker, and CLI |
| Canonical DB | SQLite (WAL, Foreign Keys, FTS5) | Transactional approvals, many-to-many *girah*/provenance, recursive SQL motif walks |
| Frontend | SvelteKit static build + TypeScript PWA | Bundled Nastaliq font, offline IndexedDB replica + mutation outbox (op IDs + tombstones) |
| Remote Access | Tailscale Serve (HTTPS over tailnet) | Reach your Bayāz on your phone privately without public exposure |
| Desktop Touchpoints | Small Python CLI + optional Waybar module | Zero-friction morning *Subah* verse and hotkey capture |
| Portability & Backups | Nightly SQLite backup API snapshots + versioned JSONL & Markdown export | Full ownership; encrypted off-device backup |

---

## 7. Three-Phase Build Roadmap

- **Phase 1 — MVP Weekend (3 screens: Today · Library · Capture):**
  - Core schema (`001_library.sql`, `002_recordings.sql`, `003_search_history.sql`), 3-layer Roman Urdu phonetic search (`normalize.py`, `phonetic.py`, `rank.py`), claim-based attribution, simple recency+Dil resurfacer, JSONL/Markdown export, and tests.
  - *Exit gate:* All 6 Roman Urdu spelling pairs match; one *sher* links to multiple recordings; disputed attribution survives export/reimport; today's card stays stable while tomorrow's rotates.
- **Phase 2 — Audio & Constellations:**
  - **High priority · Planned** — [Performance timeline for multi-poet recordings](#performance-timeline-for-multi-poet-recordings)
  - `occurrences.py` (*girah* & timeline), `lexicon.py` (concordance), `motifs.py` (typed walks), `audio/clips.py` & `audio/mehfil.py`, YouTube + local media adapters, `/mehfil` and `/lughat` views.
  - *Exit gate:* Annotate a full multi-poet qawwali, compare one *sher* across 3+ voices, run a 5-minute *Mehfil* and 5-verse motif walk.
- **Phase 3 — Capture & Living Rituals:**
  - Async enrichment worker (`proposals.py`, `review.py`), PWA share-target + IndexedDB outbox sync (`sync.py`, `outbox.ts`), full 5-signal resurfacing engine (`rituals.py`), terminal/Waybar *Subah* integration.
  - *Exit gate:* < 15s median capture, exactly-once offline sync, zero unapproved LLM attributions entering canon, full backup-to-clean-restore test.

### Performance timeline for multi-poet recordings

**High priority · Phase 2 · Planned for future work**

Today, YouTube Add saves a selection as one entry. Find the poet can identify credits for individual lines, but those lines remain part of the same entry. The goal is to import a performance once and find each verse independently by poet, text or recording.

1. Detect composition and verse boundaries from the original timed cues **before deduplication**. Keep the order of shers, dohas, stanzas, inserted verses (*girah*) and returns to earlier material.
2. Match sources and suggest authors for each verse independently. Keep the performer separate and leave uncertain or conflicting credits open for review.
3. Show an editable timeline with playback links. Allow splitting, merging and correcting boundaries, roles and credits before saving.
4. Save the reviewed timeline in one transaction. Link each distinct verse to the shared recording and preserve every occurrence and timestamp. Reimporting the same timeline must leave verse and occurrence counts unchanged.

**Acceptance example.** Import the Kabir Project’s *Maula Maula & Bhala Hua* recording. Verify that the passages attributed to Baba Zaheen Shah and Kabir are independently searchable, that each opens at its own timestamp in the same video, and that repeated verses retain all playback links after export and reimport.
