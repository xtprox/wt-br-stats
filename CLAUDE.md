# CLAUDE.md

Context for Claude Code in the wt-br-stats repository. Do not use the em dash character, only a regular hyphen.

## What this is
A local app for battle rating (BR) statistics of War Thunder battles. Every `scan_interval_sec` (150 s by default) it scans the folder with client replays (`.wrpl`, by default in `%LOCALAPPDATA%\WarThunder\Replays`), writes the results to SQLite next to the script and shows a dashboard at http://localhost:8787/.

Main metric: how much higher the maximum battle BR (the highest setup BR among all players) is than the BR of the user's setup. Only 4 values are possible: `0.0` (the user is top BR), `+0.3`, `+0.7`, `+1.0` (full uptier). The BR spread in a battle is always 1.0, so "-1.0" (full downtier) and `0.0` mean the same thing. Negative values are impossible.

## Architecture constraints (deliberate decisions)
- Python 3.11+ standard library only (`tomllib`, `sqlite3`, `http.server`). No pip dependencies.
- The SQLite file `wtbr.sqlite` lives next to the project (the path is set in `config.toml`).
- Dashboard: a single file, `wtbr/static/index.html`, with charts in plain SVG, no CDN and no frameworks. Themes: system (default, follows `prefers-color-scheme`), light, dark. The choice is kept in `localStorage`; the resolved theme is set as `data-theme` on `<html>`, and the CSS depends only on that attribute.
- The server listens only on `127.0.0.1`. POST requests are accepted only from the same Origin. The port is opened exclusively: a second copy exits with an error instead of silently sharing the port (Windows allows that by default).
- Vehicle names are optionally pulled from the datamine (`units.csv` from gszabi99/War-Thunder-Datamine). Without network access, internal IDs are shown.
- No Russian localization anywhere in the app, including vehicle names and dashboard translations (`ru` is rejected in `i18n.py`).
- Dashboard text lives only in `wtbr/locales/<code>.json`, never hardcoded in `index.html`. `en.json` is the default, the fallback for missing keys and the example for translators. The language selector keeps its choice in the `wtbr_lang` cookie (the server reads it when rendering the page); without a valid cookie `language` from `config.toml` is used.

## The .wrpl format (reverse engineered, there is no official documentation)
- Magic `0x1000ACE5` (bytes `e5 ac 00 10`) at address 0.
- `0x008`: level path, 128 bytes (for example `levels/avg_greece.bin`).
- `0x008+128+260 = 0x18C`: mission name, 128 bytes (for example `greece_Dom`, `spain_alt_BfD_norespawn`).
- `0x2AC`: u32 LE, offset of the results block. It is `0` while the battle is running. Such a file is skipped for now (`pending`) and read later. After 6 hours without results it is marked as `skipped`.
- `0x2D8`: u32 session type, `0x20` = random battle (not used yet).
- Results block: binary BLK in the FAT format (first byte `0x01`, no compression). Structure:
  - ULEB: number of names and size of the names block, then the names, separated by zero bytes;
  - ULEB: number of blocks, number of parameters, size of the parameter data, then the data;
  - parameters, 8 bytes each: `name_id:u24 | type:u8`, then a 4-byte value (inline or an offset into the parameter data);
  - blocks: ULEB `name_id` (0 = root, otherwise `names[name_id-1]`), number of parameters, number of child blocks and, if that is greater than 0, a ULEB index of the first child;
  - parameters are assigned to blocks sequentially, in block order;
  - types: 1 string (high bit = index into names), 2 int, 3 float, 4/5/6 float2/3/4, 7/8 int2/3, 9 bool, 0xA color, 0xB float12, 0xC int64.
- Useful result fields:
  - `status`: `success`/`fail`; the field is absent if the player left early;
  - `timePlayed`, `authorUserId` (the replay author, i.e. the user), `author`;
  - `player[]`: statistics (`userId`, `team`, `kills`, `groundKills`, `deaths`, `score`...);
  - `uiScriptsData.playersInfo.__int_<id>`: `name`, `id`, `team`, `country`, `clanTag`, `mrank` (economic rank of the setup), `crafts` and `crafts_info` (the full setup: `name`, `type`, `mrank`, `rank`, `rankUnused`).
- BR = `mrank / 3 + 1`, rounded to 0.1. `mrank` corresponds to `economicRankHistorical` (RB). Checked against known BR values: it matches.
- Uptier step = `max(mrank of all players) - mrank of the user` (0..3).
- Sometimes `playersInfo` is empty. The file is then `skipped` with the message "results hold no player lineups".
- The mode is determined by the vehicle types in the user's setup: has `tank`/`SPAA`/... → ground, aircraft only → air.

## Code structure
- `wtbr/blk.py`: FAT BLK parser (`parse`, `to_dict`).
- `wtbr/replay.py`: `read(path, my_user_id)` returns a battle dictionary or raises `NotReady`/`Unsupported`.
- `wtbr/db.py`: schema and access. Tables: `files` (processing state of each file), `battles`, `players`, `setups` (key = sha1 of the country, mode and sorted vehicle list; `alias` is edited from the dashboard), `unit_names`, `meta` (`last_file`, `last_file_mtime`, `last_scan`).
- `wtbr/scanner.py`: periodic scanning. A file is processed again only if its size or mtime has changed. Files less than 20 s old are skipped because they are still being written.
- `wtbr/server.py`: `GET /`, `GET /api/data`, `GET /api/status` (data version + meta; the dashboard polls it every 5 s and reloads the data only when the version changes), `GET /api/locales/<code>` (strings for switching the language without a reload), `POST /api/scan`, `POST /api/setups/<key>` with `{alias}`.
- `wtbr/i18n.py`: `load(code)` returns the language code and the strings merged over English, `available()` lists the codes that have a file. `server.py` embeds them in the page in place of `/*LOCALE*/null`.
- `wtbr/static/index.html`: dashboard. `tr(key)` gives plain text, `t(key)` gives text escaped for HTML. Filters, chart type and sorting are kept in `localStorage` under `view`. Session = battles with breaks of no more than 90 min. Step colors (`--s0`..`--s3`) have two schemes, kept in `localStorage`: `burn` (default, green 0.0 to red +1.0) and `blue` (light to dark). A new scheme needs light and dark CSS values, an entry in `STEP_INK`, an `<option>` and a `colors_<name>` text.
- `docs/dashboard.md`: user guide to the selectors, charts and table columns. Update it together with the dashboard.
- `wtbr/__main__.py`: `python -m wtbr run|scan|names`.

## Verified
On a set of 101 replays: 100 battles read, 1 skipped (no playersInfo).

## Ideas for later (not done)
- Separately count how many players had the top BR (`players_top` is already stored), to tell a "light" uptier from a "heavy" one.
- Statistics by map and by enemy nation.
- Filter by result, CSV export.
- Autostart via Windows Task Scheduler.
- The game keeps only the last ~100 replays, so the app has to run regularly, otherwise old battles disappear before they are processed.
