# CLAUDE.md

Context for Claude Code in the wt-br-stats repository. Do not use the em dash character, only a regular hyphen.

## What this is
A local app for battle rating (BR) statistics of War Thunder battles. Every `scan_interval_sec` (150 s by default) it scans the folder with client replays (`.wrpl`, by default in `%LOCALAPPDATA%\WarThunder\Replays`), writes the results to SQLite next to the script and shows a dashboard at http://localhost:8787/.

Main metric: how much higher the maximum battle BR (the highest setup BR among all players) is than the BR of the user's setup. Only 4 values are possible: `0.0` (the user is top BR), `+0.3`, `+0.7`, `+1.0` (full uptier). The BR spread in a battle (highest minus lowest setup BR) is at most 1.0 and usually exactly that (91 of 100 battles; the rest had 0.3-0.7; later also 0.0, all players at the same BR, in top BR air battles). "-1.0" (full downtier) is therefore not a separate value, it is counted as `0.0`. Negative values are impossible.

## Architecture constraints (deliberate decisions)
- Python 3.11+ standard library only (`tomllib`, `sqlite3`, `http.server`). No pip dependencies. The only exception is the build tool: `build_exe.py` installs PyInstaller, pinned in `requirements.txt`, into a temporary venv that is removed after the build, the app never imports it.
- The SQLite file `wtbr.sqlite` lives next to the project (the path is set in `config.toml`).
- Dashboard: a single file, `wtbr/static/index.html`, with charts in plain SVG, no CDN and no frameworks. Themes: system (default, follows `prefers-color-scheme`), light, dark. The choice is kept in `localStorage`; the resolved theme is set as `data-theme` on `<html>`, and the CSS depends only on that attribute.
- The server listens on `127.0.0.1` by default (`host` in `config.toml`). While it is bound to a loopback address, requests with a foreign `Host` header are rejected (protection from DNS rebinding). POST requests with a foreign `Origin` are rejected; requests without `Origin` (curl) are accepted. The port is opened exclusively: a second copy exits with an error instead of silently sharing the port (Windows allows that by default).
- Vehicle and map names are optionally pulled from the datamine (`units.csv` and `missions_locations.csv` from gszabi99/War-Thunder-Datamine), automatically when a vehicle of the user's setups or a map has no name (`Scanner.update_names`, at most once a day, after a failed download once an hour), otherwise with `python -m wtbr names`. Without network access, internal IDs are shown.
- The check for a new release (`check_updates`) is on by default (since the release after 1.0.4, decided by the user on 2026-12-28), runs at most once a day and never sends data about the user, not even the version of the app. It only shows a message, it never downloads an update.
- Nicknames, clans, squad numbers and account IDs of other players are never stored, logged or shown (data minimisation, EULA 3.2.9). The `players` table only marks the user's own row with `is_me`.
- No Russian localization anywhere in the app, including vehicle and map names and dashboard translations (`ru` is rejected in `i18n.py`).
- Dashboard text lives only in `wtbr/locales/<code>.json`, never hardcoded in `index.html`. `en.json` is the default, the fallback for missing keys and the example for translators. The language selector keeps its choice in the `wtbr_lang` cookie (the server reads it when rendering the page); without a valid cookie `language` from `config.toml` is used.

## The .wrpl format (reverse engineered, there is no official documentation)
- Magic `0x1000ACE5` (bytes `e5 ac 00 10`) at address 0.
- `0x004`: u32 version of the replay format, `replay.KNOWN_FORMATS` (101431 in December 2026, 101345 in November 2025). It did not change between the game versions 2.63.0.26 and 2.63.0.32. The game version itself was not found anywhere in the replay, neither in the header nor as text in the zlib or zstd streams. The game folder has it in `warthunder.yup`.
- `0x008`: level path, 128 bytes (for example `levels/avg_greece.bin`).
- `0x008+128+260 = 0x18C`: mission name, 128 bytes (for example `greece_Dom`, `spain_alt_BfD_norespawn`). Endings seen in 222 battles: `Dom`, `Conq1`-`Conq4`, `Bttl` (ground), `BfD_norespawn` (air).
- `0x2AC`: u32 LE, offset of the results block. It is `0` while the battle is running. Such a file is skipped for now (`pending`) and read later. After 6 hours without results it is marked as `skipped`.
- `0x2D8`: u32 session type, `0x20` = random battle. Stored in `battles.session_type`, not shown on the dashboard yet.
- `0x38C`: u32 unix time of the battle start (101 of 101 replays: start + `timePlayed` = file mtime, within seconds). Stored in `battles.start_time`. The date in the file name is when the game saved the replay, i.e. after the battle, sometimes by half an hour.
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
  - also in `player[]`: `assists`, `captureZone`, `missileEvades`, `shellIntgerceptions` (sic), `squadId`, `autoSquad`, ai kills. `elo` in `playersInfo` is always 0, the unit of `wait_time` is unknown;
  - `playersInfo` has `squad` and `auto_squad`. All members of a squad always have the same `auto_squad`; `false` means a squad made by invitation (all squads of 3-4 players and some pairs). Checked against the scoreboard of a battle on 2026-12-22: the squads with a filled badge had `false` (one of 3 players, two pairs), the ones with an outlined badge `true`. A player alone in a squad can have either value;
  - `uiScriptsData.playersInfo.__int_<id>`: `name`, `id`, `team`, `country`, `clanTag`, `mrank` (economic rank of the setup), `crafts` and `crafts_info` (the full setup: `name`, `type`, `mrank`, `rank`, `rankUnused`).
- BR = `mrank / 3 + 1`, rounded to 0.1. `mrank` corresponds to `economicRankHistorical` (RB). Checked against known BR values: it matches.
- Uptier step = `max(mrank of all players) - mrank of the user` (0..3).
- Sometimes `playersInfo` is empty. The file is then `skipped` with the message "results hold no player lineups".
- The mode is determined by the vehicle types in the user's setup: has `tank`/`SPAA`/... → ground, aircraft only → air.

### After a game update
Run the tests with `WTBR_TEST_REPLAYS` on replays from the new game version (compare the time of `warthunder.yup` with the battle), then set `TESTED_GAME` in `wtbr/replay.py` and the version in `README.md`, and add a new format version to `KNOWN_FORMATS`.

## Code structure
- `wtbr/config.py`: `load(path)` returns `Config`, the defaults overridden by `config.toml`. Unknown keys are ignored and collected in `Config.warnings`, which `__main__.py` logs. A broken file, a value of the wrong type or out of range, or a path with control characters (a Windows path in double quotes) raises `ConfigError`, shown without a traceback.
- `wtbr/unitnames.py`: downloads vehicle names (`units.csv`) and map names (`missions_locations.csv`, `location/<level>`). An unknown `names_language` falls back to English, and so does a single name in Russian (`RUSSIAN`: two Ukrainian map names in the game files are, comparing with the Russian column does not work because many names are the same in both languages). `OWN_MAPS` holds our own names for such maps and `WINTER_MAPS` the winter maps that need "(winter)" in the language of the names. They are saved with the downloaded names, so after a change run `python -m wtbr names`. `clean()` removes the icons of the game's font from a name, `db.unit_names()` applies it on reading.
- `wtbr/blk.py`: FAT BLK parser (`parse`, `to_dict`).
- `wtbr/replay.py`: `read(path, my_user_id)` returns a battle dictionary or raises `NotReady`/`Unsupported`. A results block that cannot be parsed raises any other exception, so the file becomes `error`, not `skipped`.
- `wtbr/db.py`: schema and access. Tables: `files` (processing state of each file), `battles`, `players`, `setups` (key = sha1 of the country, mode and sorted vehicle list; `alias` is edited from the dashboard; `br` and `units` are from its newest battle, the game can change BRs, so the dashboard takes the BR of a battle from `battles.my_br`), `unit_names`, `map_names` (key = `battles.level`; `mapName()` in `index.html` adds "(winter)" to the name of the normal map for `_snow` levels without a name of their own), `meta` (`last_file`, `last_file_mtime`, `last_scan`, `folder_problem` = the replays folder that could not be opened or empty, `error_files` = number of `error` files still on disk, `missed_battles` = JSON `{from, to}` of the last period from which the game may have deleted replays before they were read, `names_updated` and `map_names_updated` = unix time of the last successful download of vehicle and map names, `release_checked` = unix time of the last check for a new release, also a failed one, `latest_release` = its tag; the dashboard shows `folder_problem` and `error_files` as a message). The structure is upgraded automatically at startup: `SCHEMA` is version 0 and is never edited, every change is a new entry at the end of `MIGRATIONS`, and released entries are never changed. The version is in `PRAGMA user_version`. All missing migrations run in one transaction after a backup to `<name>.backup-<YYYYMMDD-HHMMSS>.sqlite` (local time); a database newer than the code is refused. `daily_backup()` runs after every scan: `<name>.daily-<YYYYMMDD>.sqlite`, at most one a day and only after new battles (`meta.backup_last_battle`), the newest `backup_keep` stay.
- `wtbr/scanner.py`: periodic scanning. `pending` files (no results yet, or the file could not be opened) are read again on every scan. `ok`, `skipped` and `error` files are processed again only if their size or mtime has changed, so a parser fix does not reach them by itself: `python -m wtbr rescan` (`scan_once(retry_failed=True)`) reads `skipped` and `error` files again, but not `ok` ones. Files less than 20 s old are skipped because they are still being written. Each scan also fills the columns added later (`db.DETAILS` and `players.premade`, `replay_format` is `NULL` until then) by reading the whole replay again, `_fill_details`. An unknown replay format version is only logged. Each scan also fills a missing `session_type` and `start_time` from replays that still exist; `NULL` means the replay was already gone (then `started_at` is an estimate: the time from the file name minus `time_played`). Two replays with the same `start_time` and `my_user_id` are one battle (renamed or copied file): the later processed name replaces the earlier one.
- `wtbr/server.py`: `GET /`, `GET /api/data` (`battles[].enemies` = players of each nation in the enemy team, `battles[].player_brs` = players of each BR in both teams, `br_kd` = their kills and deaths without the user, `my_place`, `top_*` and `premade_*` = numbers per team, `enemy_units` = vehicles in enemy setups per battle, as indexes into one list to keep the answer small), `GET /api/status` (data version + meta; the dashboard polls it every 5 s and reloads the data only when the version changes), `GET /api/locales/<code>` (strings for switching the language without a reload), `POST /api/scan`, `POST /api/setups/<key>` with `{alias}`.
- `wtbr/releases.py`: `ReleaseCheck`, created only by the `run` command and not with `check_updates = false`. `Scanner.run_forever` calls `update()`, also after a failed scan. `server.py` adds `meta.new_release` to its answers (empty if there is nothing newer), compared on every request, so the message goes away after an update. The version `dev` cannot be compared, then no request is made.
- `wtbr/i18n.py`: `load(code)` returns the language code and the strings merged over English, `available()` lists the codes that have a file. `server.py` embeds them in the page in place of `/*LOCALE*/null`.
- `wtbr/version.py`: `current()` is the version shown on the dashboard and logged at startup: `from_git()` when run from source, `version.txt` in the exe (written by `build_exe.py`, never in the repository), `dev` if unknown. `server.py` embeds it in the page together with the strings.
- `wtbr/static/index.html`: dashboard. `tr(key)` gives plain text, `t(key)` gives text escaped for HTML. The charts and tables are on four tabs (`.panel`), all of them are always drawn. Filters, tab, chart type and sorting are kept in `localStorage` under `view`. The mode filter defaults to the most played mode (nothing saved in `view`); `all` is an explicit choice. Win shares are always of all battles: `unknown` results (left early) are often losses, excluding them showed about 80% instead of the real 56%. The range of the win share is a 95% Wilson interval (`shareRange`). Session = battles with breaks of no more than 90 min. Step colors (`--s0`..`--s3`) have two schemes, kept in `localStorage`: `burn` (default, green 0.0 to red +1.0) and `blue` (light to dark). A new scheme needs light and dark CSS values, an entry in `STEP_INK`, an `<option>` and a `colors_<name>` text.
- `docs/dashboard.md`: user guide to the selectors, charts and table columns. Update it together with the dashboard.
- `wtbr/__main__.py`: `python -m wtbr run|scan|rescan|names`.
- `build_exe.py`: builds `dist/wtbr-<version>-windows-<arch>.zip` (PyInstaller, one folder, not signed) in a temporary folder, so local configs and databases cannot get into it. The version comes from the latest `v*` git tag (`git describe`), there is no version number in the code and no version bump commits. A new data folder in `wtbr/` needs an `--add-data` there. In the exe `config.ROOT` is the folder of `wtbr.exe`, not the project.
- `wtbr_exe.py`: entry point of the exe. After an error it waits for Enter if the console window belongs only to it (double click).

## Verified
On a set of 101 replays: 100 battles read, 1 skipped (no playersInfo).

All 101 were random battles (`0x20`). Other session types, arcade BR and naval battles are unverified.

## Tests
`python -m unittest` in the project folder: standard library only, no network, about 40 seconds. Test modules do not depend on each other (`python -m unittest tests.test_db`), so they can run at the same time. Run it before every commit and add tests together with every change.
- `tests/fake_replay.py` builds made-up `.wrpl` files (`encode_blk` is the reverse of `blk.py`). Never put real replays or results blocks into the repository, they hold the nicknames and IDs of other players.
- Set `WTBR_TEST_REPLAYS` to a folder with real replays to also check the parser on them. Do it after every change in `blk.py` or `replay.py`.
- `tests/test_app.py` checks that all translations have the same keys and placeholders as `en.json` and that the texts used in `index.html` exist.
- `tests/test_dashboard.py` opens the dashboard in headless Chrome, Edge or Chromium and checks the drawn text (skipped without a browser, fails without one when `CI` is set). `run_js()` runs JavaScript in the page, to click or to call its functions. Check tooltips and the look in the browser.
- `.github/workflows/tests.yml` runs all tests for every pull request and every push to `main`: Windows with the oldest supported and the newest Python, Linux with the newest one.
- `.github/workflows/build.yml` runs `build_exe.py` for the same events, only as a check. For a pushed `v*` tag it also runs the tests and makes a draft release with the archive and its checksum, which the user publishes by hand. A release published by a workflow with `GITHUB_TOKEN` would not start `virustotal.yml`, so do not publish it automatically without changing that. An existing release is never changed.
- `build.yml` sets `PYINSTALLER_COMPILE_BOOTLOADER`, so `build_exe.py` compiles the PyInstaller bootloader. Reason: on 2026-12-26 three engines flagged `wtbr.exe` 1.0.0 (CrowdStrike, SecureAge, Skyhigh, all generic names), not the zip. 1.0.1, the first release with it, was flagged by two (CrowdStrike and SecureAge, the same names), the zip by none. `version_info()` fills in the file properties.
- `.github/workflows/virustotal.yml` runs when a release is published, or by hand with a tag: uploads the zip and the `wtbr.exe` in it to VirusTotal (secret `VIRUSTOTAL_API_KEY`) and writes the report links between the `virustotal` markers in the release text. A detection does not fail it. The public API is for non-commercial use, 4 requests a minute, 500 a day, files up to 32 MB.
- CodeQL runs from the default setup in the repository settings, there is no workflow file for it (a file would conflict with it).

## Wanted by the user (crossed out = done)
Asked for on 2026-12-26.
- ~~SHA-256 checksum of the release archive as a separate file.~~ Done: `write_checksum` in `build_exe.py`.
- ~~Automatic antivirus scan of releases with a badge in `README.md`.~~ Done with VirusTotal, `virustotal.yml`. The badge only links to the latest release, where the reports are. Possible later: a badge with numbers ("0 of N detections"), from a JSON file for a shields.io endpoint badge.
- ~~More badges in `README.md`: build, security scan and others.~~ Done.

## Ideas for later (crossed out = done)
- ~~`rescan` command: read `skipped` and `error` files again. Needed after a game update breaks the parser and it gets fixed, before the game deletes those replays.~~ Done.
- ~~Tests with `unittest` (standard library) and a small anonymized results block.~~ Done, with made-up replays instead of an anonymized block.
- Filter by session type (`battles.session_type`, already stored): all types are mixed into the statistics now. Check which BR `mrank` means in arcade battles.
- ~~Show scan problems on the dashboard: missing replays folder, number of `error` files.~~ Done.
- ~~Refresh vehicle names automatically, for example when an unknown vehicle appears.~~ Done.
- ~~Recognize renamed replays.~~ Done, by the start time from the header.
- ~~Log rotation and a database backup (battles cannot be rebuilt once their replays are gone).~~ Done.
- ~~Separately count how many players had the top BR, to tell a "light" uptier from a "heavy" one.~~ Done: shown as a number (battles table, distribution tooltip), without a light/heavy threshold, the real counts have no clear gap.
- ~~Statistics by map and by enemy nation.~~ Done.
- ~~Filter by result, CSV export.~~ Done: the export is made in the browser from the filtered battles (`CSV_COLUMNS` in `index.html`).
- ~~Autostart via Windows Task Scheduler.~~ Done: the setup with `run.bat` is described in `README.md`.
- ~~Show the app version on the dashboard.~~ Done.
- ~~Warn when battles were deleted before they were read.~~ Done, `Scanner._check_missed`. Checked on 224 replays: the game keeps exactly 100 of its own files (`#<date> <time>.wrpl`), deletes the oldest first and does not count or delete renamed ones.
- The game keeps only the last 100 replays, so the app has to run regularly, otherwise old battles disappear before they are processed.

Suggested by Claude on 2026-12-26, only the crossed out ones are approved by the user:
- ~~Build releases in GitHub Actions when a `v*` tag is pushed.~~ Done, `build.yml`.
- ~~Build attestation in `build.yml` (`actions/attest`, checked with `gh attestation verify`): it proves that the archive was built from this repository, a checksum next to the archive only shows that the download is intact.~~ Done, only for tags, in the `release` job. It first runs with the first tag after 1.0.1: check that release with `gh attestation verify`.
- Code signing of `wtbr.exe`, wanted by the user. Checked on 2026-12-26, SignPath Foundation is tried first. Signing does not remove the SmartScreen warning at once: a signed file or publisher still has to build up reputation (Microsoft: weeks and hundreds of installs), EV certificates no longer skip it.
  - SignPath Foundation: free, works from GitHub Actions (`signpath/github-action-submit-signing-request`), the publisher shown is "SignPath Foundation". Each release needs a manual approval. Requires an OSI license, a released and maintained project with "verifiable reputation" (no number given), MFA, a "Code signing policy" in the README (done, it says that releases are not signed yet) and on the release page (missing), and product name and version in the exe (done). Next: the user applies at https://signpath.org/apply . The policy cannot use their standard sentence about no network transfers, because the vehicle names are downloaded automatically: any new network request of the app has to be added to the privacy policy in `README.md`.
  - Certum Open Source Code Signing in the Cloud: 49 EUR a year, the publisher shown is "Open Source Developer <real name>". Codes come from a phone app, so signing from GitHub Actions is unconfirmed.
  - Microsoft Artifact Signing: individuals only from the USA and Canada, from 9.99 USD a month.
- ~~Open the dashboard in the browser when `wtbr.exe` starts (`webbrowser` from the standard library), with a key in `config.toml` to turn it off for autostart.~~ Done: `open_browser`, on by default only in the exe.
- ~~Tell on the dashboard when a newer release exists. It is a request to GitHub, so off by default or at most once a day, and never with any data about the user.~~ Done: `check_updates`, at most once a day, at first off by default, on since 2026-12-28.
- Uptier by hour of the day and day of the week, from `battles.start_time`: matchmaking depends on who is online. Needs many battles, gray out small groups like the other tables.
- Compare battles in an invited squad with battles alone, from `players.premade` of the user's own row.
- ~~Readable map names instead of the internal ones (`avg_greece`).~~ Done, from `missions_locations.csv`. On 2026-12-26 it had 56 of the 59 levels in the user's database, the other 3 are winter maps.
- ~~Fix the Summary tiles table in `docs/dashboard.md`: an empty line cuts off its last row (K/D).~~ Done.
