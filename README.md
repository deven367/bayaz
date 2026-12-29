# Bayāz · بیاض

[![CI](https://github.com/deven367/bayaz/actions/workflows/ci.yml/badge.svg)](https://github.com/deven367/bayaz/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/bayaz)](https://pypi.org/project/bayaz/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue)](pyproject.toml)

A poetry and listening notebook for Urdu and Persian ghazals, qawwali, and Bhakti verse. Keep the whole poem, the moment a singer changed a line, and your own reading together on your computer.

[Explore a couplet and try the setup guide](https://stilltrying.io/bayaz/) · [Agent instructions](https://github.com/deven367/bayaz/blob/master/SKILL.md)

## Set up with any coding agent

Paste this line into a coding agent that can run commands on your computer.

```text
Set up https://github.com/deven367/bayaz on this computer using its SKILL.md, verify it works, and open my local notebook.
```

The agent installs a reusable `bayaz start` command, checks the local app and opens it. No account or API key is needed.

## Run it yourself

With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed, run this in a terminal or PowerShell.

```sh
uvx bayaz start
```

Open [127.0.0.1:8742](http://127.0.0.1:8742/) and leave the terminal running. Press Ctrl+C to stop. Run the same command to return. For a permanent installation, follow [the install step](https://github.com/deven367/bayaz/blob/master/SKILL.md).

On first launch, Bayāz creates a notebook with 37 verses and two channel bookmarks. It skips the sample collection if a database already exists. Use `serve` instead of `start` to begin with a blank notebook.

## Inside the notebook

- **Read a whole poem.** Pick a verse on Today or browse the Library. Switch on Urdu alongside Devanagari, Roman transliteration and English meanings. Select an underlined word to see its definition.
- **Follow a performance.** In a *mehfil* (a musical gathering), switch between the order sung on stage and the original poem. Jump to the moment a singer borrows another poet’s line.
- **Search by ear.** Try `der haram`, `दैर` or `دیر و حرم`. Phonetic matching helps when you remember the sound but are unsure of the spelling.
- **Keep your own copy.** The Export menu offers a readable Markdown notebook or a full JSONL archive you can restore.

## Your data

Bayāz stores your library in SQLite at `~/.local/share/bayaz/bayaz.db`. Set `BAYAZ_DB_PATH` to choose another file. The app has no login, so keep it on the default loopback address. Keep exports private because they include your notes.

Reading and local searches work offline after installation. Playback, imports and external poet lookups contact the respective services. Install [yt-dlp](https://github.com/yt-dlp/yt-dlp#installation) on your PATH for YouTube imports and channel sync.

## Collect from YouTube

Open **Stats → Browse videos → Inspect & collect** or paste a link in **Capture**. The **Add** button saves the visible lines as one entry. Tick specific lines to save just those, even across searches. Use **Edit before saving** to correct a credit or add notes.

Bayāz groups repeated lines and partial captions in first-sung order. **Show all cues** lets you choose a particular rendition. Direct Add keeps timestamps for repeated selections and reopens the existing entry if you add the same lines from the same upload again. English subtitles supply the meaning. If only a translation is available, enter the original verse in the editor.

Performer credits come from the description, artist metadata or title. An uncredited video stays playable under **Unknown performer** and does not count as a named artist in Stats.

## Find the poet

Open **Find the poet** on a saved entry. It opens automatically after YouTube imports. Bayāz compares the preferred reading with sourced attributions in your notebook and a public Ajab Shahar catalogue cached in memory for up to an hour. This comparison runs locally. For a wider search, select a distinctive line and click **Search archives**. Only that line goes to Rekhta and Sufinama, plus Hindwi for Hindi.

Each result links to its source and shows the lines it matched. Close wording, shared refrains and quoted verses can point to different authors. Check the source before saving. New credits start as suggestions. A partial match stays with the cited lines so one poet does not receive credit for an entire medley. Review saved sources under **Attribution & evidence**.

## From a source checkout

```sh
git clone https://github.com/deven367/bayaz.git
cd bayaz
uv run --locked bayaz start
```

Run the following commands from the checkout. With a persistent install, replace `uv run bayaz` with `bayaz`.

## CLI commands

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
uv run --locked pytest -v
```

See [docs/architecture.md](https://github.com/deven367/bayaz/blob/master/docs/architecture.md) for the design notes and roadmap.
