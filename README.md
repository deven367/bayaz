# Bayāz (بیاض)

A quiet, local-first storehouse for collecting, understanding, and revisiting Urdu/Persian ghazals, Sufi qawwalis, and Bhakti/folk mystic poetry (*ash'aar*, *dohas*, *kafis*, *bhajans*).

## Quickstart

```bash
cd ~/projects/bayaz
uv sync
uv run bayaz seed      # Seeds 15 verified verses + The Dream Journey & Ajab Shahar channels
uv run bayaz serve     # Opens the quiet reading room at http://127.0.0.1:8742
```

## Reading a verse

Bayāz shows **Devanagari, Roman transliteration, then English meaning** when available. The header’s **Urdu script** switch remembers your choice on this device. Urdu stays visible when it is the only script. Open **Glossary** to search by spelling or English meaning.

Run `uv run bayaz seed` again on an older notebook to add missing Devanagari text and the English meaning for the Raziuddin verse. The new Devanagari lines are editorial transliterations of the starter readings. Your own captures use the scripts and meanings you supply.

## Features

- **Quiet Reading Room (`Today · Library · Glossary · Channels · Stats · Capture`)**: warm paper-and-ink light mode + obsidian dark mode, local `Noto Nastaliq Urdu` & Devanagari typography, zero external CDNs.
- **Multi-Script & Phonetic Search**: searches Roman Urdu (`der haram`, `deewane`, `kadam`, `aaina`), Urdu Nastaliq (`دیر و حرم`), and Devanagari (`चदरिया`, `कबीरा`) via SQLite FTS5 + phonetic reranking.
- **Poem vs. Performance**: supports multiple readings (*As sung / As published* diff highlight), evidence-backed attribution claims (`accepted` / `disputed` / `traditional`), dual *Ishq-e-Haqiqi* & *Ishq-e-Majazi* readings, and timestamped recording links.
- **YouTube imports** use local `yt-dlp` to fetch credits and human-authored Hindi, Urdu and English subtitles from channels such as **The Dream Journey** and **ajab shahar - kabir project**.
- **Portable Ownership**: SQLite (WAL + FTS5) stored at `~/.local/share/bayaz/bayaz.db` (override via `BAYAZ_DB_PATH`) with lossless JSONL export/import and readable Markdown export.

## Collect from YouTube

Open **Stats → Browse videos → Inspect & collect** or paste a link in **Capture**. **Add to Bayāz** saves the visible lines as one entry. Tick specific lines to save just those, even across searches. Use **Edit before saving** to correct a credit or add notes.

Bayāz groups repeated lines and partial captions in first-sung order. **Show all cues** lets you choose a particular rendition. Direct Add keeps timestamps for repeated selections and reopens the existing entry if you add the same lines from the same upload again. English subtitles supply the meaning. If only a translation is available, enter the original verse in the editor.

Performer credits come from the description, artist metadata or title. An uncredited video stays playable under **Unknown performer** and does not count as a named artist in Stats.

**High-priority upgrade planned** — The [performance timeline](docs/architecture.md#performance-timeline-for-multi-poet-recordings) will let you split one recording into individually searchable verses, review each poet’s credit and keep every repeat timestamp.

## Find the poet

Open **Find the poet** on a saved entry. It opens automatically after YouTube imports. Bayāz compares the preferred reading with sourced attributions in your notebook and a public Ajab Shahar catalogue cached in memory for up to an hour. This comparison runs locally. For a wider search, select a distinctive line and click **Search archives**. Only that line goes to Rekhta and Sufinama, plus Hindwi for Hindi.

Each result links to its source and shows the lines it matched. Close wording, shared refrains and quoted verses can point to different authors. Check the source before saving. New credits start as suggestions. A partial match stays with the cited lines so one poet does not receive credit for an entire medley. Review saved sources under **Attribution & evidence**.

## CLI Commands

```bash
uv run bayaz today                                        # Today's stable resurfaced verse
uv run bayaz today --next                                 # Another page for today
uv run bayaz search "der haram"                           # Phonetic Roman Urdu search
uv run bayaz search "चदरिया"                              # Devanagari search
uv run bayaz search "دیر و حرم"                           # Urdu script search
uv run bayaz channels                                     # List saved YouTube channels
uv run bayaz sync                                         # Sync full video catalogs for all channels
uv run bayaz stats                                        # Print archive & channel progress dashboard
uv run bayaz yt "https://www.youtube.com/watch?v=7z9dM2E1Zl8"  # Inspect video credits & subtitles
uv run bayaz capture                                      # Interactive terminal capture
uv run bayaz export --format markdown                     # Readable Markdown backup
uv run bayaz export --format jsonl > bayaz-backup.jsonl   # Lossless JSONL backup
uv run bayaz import bayaz-backup.jsonl                    # Restore into a fresh DB
```

## Development & Tests

```bash
uv run pytest -v
```

See [docs/architecture.md](docs/architecture.md) for the full architectural blueprint.
