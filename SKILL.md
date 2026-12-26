---
name: bayaz
description: Install, start, and verify the Bayāz poetry and listening notebook on the user's own computer. Use when someone asks to set up Bayāz or reopen their local reading room.
---

# Set up Bayāz

Work on the computer where the user wants to read. A remote sandbox's localhost won't open on their PC. Use their normal account. Bayāz runs locally without a separate hosting service, API key, or login.

1. **Check for an existing copy.** If Bayāz is already running on `http://127.0.0.1:8742/`, verify it as below and reopen it. Reuse a working `bayaz start` command or run `uv run --locked bayaz start` inside an existing checkout. Leave unrelated programs and any existing notebook in place.
2. **Install once.** If `uv` is missing, use [Astral's installation instructions](https://docs.astral.sh/uv/getting-started/installation/) for the user's OS. Install Bayāz in a user-level tool environment. This also lets uv fetch Python 3.14 if needed.

   ```sh
   uv tool install --python 3.14 https://github.com/deven367/bayaz/archive/refs/heads/master.zip
   ```

   If the shell cannot find `bayaz`, use the executable in the directory printed by `uv tool dir --bin` (`bayaz.exe` on Windows). Avoid replacing an unrelated command.
3. **Start locally.** Run `bayaz start` in a terminal or a process that will stay alive after your reply. It creates a new notebook with sample verses only when the database is missing. If another program uses port 8742, use `bayaz start --port 8743` and adjust the URL. Keep the loopback address because there is no authentication.
4. **Verify and open.** Wait for the local URL to serve the Bayāz HTML page and for `/api/stats` to return JSON with a `verses` count. A fresh notebook has 37 verses. Existing notebooks can have any count. Open the working URL in the user's browser when possible, then give them the link and the exact restart command. Explain how to stop the process (Ctrl+C in its terminal, or the process ID you started).

The default notebook is `~/.local/share/bayaz/bayaz.db` under the user's home directory. Respect `BAYAZ_DB_PATH` if set. Keep the database, exports and personal notes on the user's machine. Setup needs no data upload, external search, channel sync or sample reload. Only YouTube imports and channel sync need the optional `yt-dlp` executable.
