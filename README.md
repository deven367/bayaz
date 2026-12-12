# Bayāz (بیاض)

A quiet, local-first storehouse for collecting, understanding, and revisiting Urdu/Persian ghazals, Sufi qawwalis, and Bhakti/folk mystic poetry (*ash'aar*, *dohas*, *kafis*, *bhajans*).

## Quickstart

```bash
cd ~/projects/bayaz
uv sync
uv run bayaz seed      # Seeds 15 verified verses + The Dream Journey & Ajab Shahar channels
uv run bayaz serve     # Opens the quiet reading room at http://127.0.0.1:8742
```

## Features

- **Quiet Reading Room (`Today · Library · Lughat · Channels · Capture`)**: warm paper-and-ink light mode + obsidian dark mode, local `Noto Nastaliq Urdu` & Devanagari typography, zero external CDNs.
- **Multi-Script & Phonetic Search**: searches Roman Urdu (`der haram`, `deewane`, `kadam`, `aaina`), Urdu Nastaliq (`دیر و حرم`), and Devanagari (`चदरिया`, `कबीरा`) via SQLite FTS5 + phonetic reranking.
- **Poem vs. Performance**: supports multiple readings (*As sung / As published* diff highlight), evidence-backed attribution claims (`accepted` / `disputed` / `traditional`), dual *Ishq-e-Haqiqi* & *Ishq-e-Majazi* readings, and timestamped recording links.
- **YouTube Channels & Subtitle Picker**: pre-configured with **The Dream Journey** and **ajab shahar - kabir project**; uses local `yt-dlp` to fetch credits and human-authored Hindi/Urdu/English subtitles with timestamps directly into an editable Capture draft.
- **Portable Ownership**: SQLite (WAL + FTS5) stored at `~/.local/share/bayaz/bayaz.db` (override via `BAYAZ_DB_PATH`) with lossless JSONL export/import and readable Markdown export.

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
