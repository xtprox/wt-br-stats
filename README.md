# wt-br-stats

[![Tests](https://github.com/xtprox/wt-br-stats/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/xtprox/wt-br-stats/actions/workflows/tests.yml)
[![Build](https://github.com/xtprox/wt-br-stats/actions/workflows/build.yml/badge.svg?branch=main)](https://github.com/xtprox/wt-br-stats/actions/workflows/build.yml)
[![CodeQL](https://github.com/xtprox/wt-br-stats/actions/workflows/github-code-scanning/codeql/badge.svg?branch=main)](https://github.com/xtprox/wt-br-stats/actions/workflows/github-code-scanning/codeql)
[![VirusTotal](https://img.shields.io/badge/VirusTotal-scan_reports-blue?logo=virustotal)](https://github.com/xtprox/wt-br-stats/releases/latest)
[![Release](https://img.shields.io/github/v/release/xtprox/wt-br-stats)](https://github.com/xtprox/wt-br-stats/releases/latest)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue?logo=python&logoColor=white)](#requirements)
[![License: MIT](https://img.shields.io/github/license/xtprox/wt-br-stats)](LICENSE)

Battle rating (BR) statistics for War Thunder battles, taken from replay files.

Every few minutes the app checks the replays folder (`.wrpl`), extracts the setups of all players from each new battle and stores them in SQLite:

- your BR (the BR of your setup) and the maximum battle BR (the highest setup BR among all players);
- the difference between them: `0.0` (you are top BR), `+0.3`, `+0.7`, `+1.0` (full uptier);
- map, mode, result, how many players had a higher BR, your kills, deaths, assists, zone captures and place in the team;
- setups and statistics of every player in the battle, without nicknames, clans or account IDs (the `players` table).

The dashboard opens at http://localhost:8787/ and has four tabs, with filters by mode, setup, result, dates and session for all of them:

- **Overview**: how often you get each BR difference, in total, by session and by your BR, and the results by difference;
- **Your setups**: a table of your setups and your average numbers;
- **Teams**: results by team balance, the BRs of the players, enemy nations and the vehicles most common in enemy setups;
- **Battles**: results by mission type and map, and a table of all battles with CSV export.

Every selector, chart and table column is explained in the [dashboard guide](docs/dashboard.md).

![](docs/dashboard.png)

The app has no external dependencies, only the Python standard library.

An open dashboard updates by itself within a few seconds of a new battle being saved, keeping the selected filters. New replays are looked for every `scan_interval_sec`.

At the top of the page you can choose the theme (system by default, light or dark) and the color scheme of the BR steps (green to red by default, or blue). The browser remembers both, along with the filters, the open tab, the chart type and the sorting of the battles table. **Reset** clears the filters.

## Requirements

- Windows (Linux also works if you set `replays_dir`).
- Python 3.11 or newer (`winget install Python.Python.3.12`), or the [Windows version without Python](#windows-version-without-python).
- Replay autosave enabled in the game. Replays are stored in `%LOCALAPPDATA%\WarThunder\Replays`.

## Windows version without Python

You can build `wtbr.exe` yourself. Python is needed only for the build, the result runs on computers without it:

```bat
git clone <url> wt-br-stats
cd wt-br-stats
.\build.bat
```

This needs Windows, Python 3.11 or newer and internet access. The script installs [PyInstaller](https://pyinstaller.org/) from `requirements.txt` into a temporary virtual environment, which is removed after the build (your own Python is not changed), and creates `dist/wtbr-<version>-windows-amd64.zip` and its checksum, `wtbr-<version>-windows-amd64.zip.sha256`. The version comes from the latest git tag, see [Releases](#releases). You can also double-click `build.bat`, or run `python build_exe.py`, which does the same without waiting for a key at the end.

Unpack the archive into a folder you can write to (not `Program Files`) and start `wtbr.exe`. The dashboard, http://localhost:8787/ , opens in your browser. Closing the console window stops the app.

- `config.toml`, the database and the log are kept next to `wtbr.exe`. To change the defaults, copy `config.example.toml` to `config.toml` in the same folder.
- The commands are the same as below, with `wtbr.exe` instead of `python -m wtbr`, for example `wtbr.exe rescan`.
- Dashboard translations are in `_internal\wtbr\locales`.
- To update, stop the app and unpack the new version over the old one. The settings and the database are not in the archive, so they stay. Edits to the bundled translations are overwritten.
- For autostart, put a shortcut to `wtbr.exe` in the startup folder (`Win+R` → `shell:startup`). To keep the browser from opening every time, set `open_browser = false` in `config.toml`.
- The exe is not signed, so Windows SmartScreen may warn about it at the first start (**More info** → **Run anyway**). See the [code signing policy](#code-signing-policy).

### Checking a downloaded archive

To make sure the archive was not damaged or changed on the way, compare its SHA-256 with the one in the `.sha256` file next to it (`-eq` ignores the case of the letters). In PowerShell, in the folder with both files:

```powershell
$zip = "wtbr-<version>-windows-amd64.zip"
(Get-FileHash $zip).Hash -eq (Get-Content "$zip.sha256").Split()[0]
```

It has to print `True`. On Linux: `sha256sum -c <file>.sha256`.

The checksum only shows that the download is intact. Releases after 1.0.1 also have an [attestation](https://docs.github.com/en/actions/concepts/security/artifact-attestations), a signed record that GitHub Actions built this exact archive from the code in this repository, and not somebody on their own computer. To check it, install the [GitHub command line tool](https://cli.github.com/), sign in with `gh auth login` and run this in the folder with the archive (`Loading digest ... failed` means that the file is not there):

```powershell
gh attestation verify wtbr-<version>-windows-amd64.zip --repo xtprox/wt-br-stats
```

New releases are also sent to [VirusTotal](https://www.virustotal.com/), with links to the reports in the text of the release. A few antivirus programs may report unsigned programs made with PyInstaller by mistake.

## Running from source

```bat
git clone <url> wt-br-stats
cd wt-br-stats
python -m wtbr run
```

To change the defaults, first copy the example config (optional):

```bat
copy config.example.toml config.toml
```

Then open http://localhost:8787/ . The first run processes every replay in the folder and downloads vehicle and map names from the public datamine (without internet access, the tables show internal identifiers).

Other commands:

| Command | What it does |
|---|---|
| `python -m wtbr run` | scanner + dashboard (default) |
| `python -m wtbr scan` | process new replays once and exit |
| `python -m wtbr rescan` | same as `scan`, but also retry replays that could not be read before (marked as `skipped` or `error`) |
| `python -m wtbr names` | download vehicle and map names again |
| `run.bat` | run in a separate console window; closing it stops the app |

Options for every `python -m wtbr` command: `--config <path>` uses another config file, `-v` writes a more detailed log.

Vehicle names are downloaded automatically when one of your setups has a vehicle without a name: at the first start and when you play a new vehicle after a game update. The public datamine may get new vehicles later than the game, so until then the download (about 6 MB) is repeated once a day. Map names are a separate small file (less than 0.1 MB), downloaded in the same way when a battle has a map without a name. Run `python -m wtbr names` after changing `names_language`, then reload the dashboard.

The game keeps only the last ~100 replays and deletes older ones, but battles stay in the database forever. If the app was off for so long that some may have been deleted unread, the dashboard says so. You can rename or copy a replay: the battle is still counted once.

The log is written to `wtbr.log` and the database to `wtbr.sqlite`, both next to the project. The database holds your account ID, but no nicknames, clans or account IDs of other players. At 1 MB the log is renamed to `wtbr.old.log`, replacing the previous one, and a new log is started.

### Backups

Old battles cannot be read again once the game has deleted their replays, so the app copies the database by itself: at most once a day, after a replay check, if there are new battles. The copies are named by date, for example `wtbr.daily-20261219.sqlite`, and the last 7 are kept. By default they are next to the database, which does not protect from a disk failure: set `backup_dir` in `config.toml` to a folder on another disk or in a cloud drive. Copies made by older versions of the app, including the one made before the database is upgraded (`wtbr.backup-<date>-<time>.sqlite`), still hold the nicknames and IDs of other players: delete them if you do not want to keep those.

To restore a copy, stop the app, rename the current `wtbr.sqlite` and copy the backup to `wtbr.sqlite`. Battles played since then are added again if their replays still exist.

### Updating

Stop the app, run `git pull` and start it again. If the new version needs a different database structure, the app upgrades the database by itself at startup and first saves a copy next to it, named after the date and time of the upgrade, for example `wtbr.backup-20261218-233658.sqlite`. If the upgrade fails, the database stays as it was and the app exits with an error. Copies are never deleted automatically, you can remove them once everything works.

The app asks GitHub at most once a day for the latest release and shows a message on the dashboard when there is a newer one. It never downloads or installs an update by itself. To turn the check off, set `check_updates = false` in `config.toml` and restart the app.

### Autostart

The simplest way: a shortcut to `run.bat` in the startup folder (`Win+R` → `shell:startup`). Or use Task Scheduler: trigger "At log on", action `run.bat` from the project folder.

## Configuration

All keys in `config.toml` are optional, see `config.example.toml`. Write Windows paths in single quotes, for example `db_path = 'D:\Games\wtbr.sqlite'`: in double quotes a backslash has a special meaning. The app does not start with a value it cannot use and says which one it is. Unknown keys, such as misspelled ones, are ignored with a warning in the log.

| Key | Default | |
|---|---|---|
| `replays_dir` | `%LOCALAPPDATA%\WarThunder\Replays` | replays folder |
| `scan_interval_sec` | `150` | how often to check the folder |
| `host`, `port` | `127.0.0.1`, `8787` | dashboard address |
| `open_browser` | `true` for `wtbr.exe`, `false` from source | open the dashboard in the browser at startup |
| `check_updates` | `true` | look for a new release on GitHub once a day and tell about it on the dashboard |
| `db_path` | `wtbr.sqlite` | SQLite database |
| `log_file` | `wtbr.log` | log file |
| `backup_dir` | next to the database | folder for daily database copies |
| `backup_keep` | `7` | how many daily copies to keep, `0` turns them off |
| `my_user_id` | replay author | your account ID, [lookup here](https://store.gaijin.net/user.php) |
| `language` | `en` | default dashboard language, a file name from `wtbr/locales` without `.json` |
| `names_language` | `english` | language of vehicle and map names: `english`, `ukrainian`, `german`, `french`, `polish` |

### Dashboard translations

The language is switched with the selector at the top of the dashboard. The choice is kept in a cookie and takes priority over `language` in `config.toml`, which sets the language for browsers where nothing has been picked yet (English by default).

The dashboard comes in English and Ukrainian. All of its text is in `wtbr/locales/en.json`, which also serves as the example for other languages. To add your own:

1. Copy `wtbr/locales/en.json` to a file named after your language code, for example `wtbr/locales/de.json` or `pt-BR.json`.
2. Translate the values. Keep the keys and the placeholders in braces, such as `{n}` or `{file}`. Save the file as UTF-8.
3. Reload the dashboard and pick the language in the selector. No restart is needed.

After that, edits to the file show up when you reload the page. Missing keys are shown in English. If the file is missing or is not valid JSON, the whole dashboard stays in English and the reason is written to `wtbr.log`.

`battles_count` holds plural forms. `other` is required; add the forms your language uses: `zero`, `one`, `two`, `few`, `many`. For example, Polish needs `one`, `few`, `many` and `other`.

Vehicle and map names are set separately with `names_language`. Russian (`ru`) is not supported.

## How it works

A client replay (`.wrpl`) has a header, a stream of battle packets and, at the end, a results block in the Gaijin BLK format (binary FAT). The offset of this block is stored in the header at `0x2AC`; while the battle is running it is `0`, so unfinished files are skipped and checked again later.

The results block contains `uiScriptsData.playersInfo`: for each player, the nickname, ID, team, nation, full setup (`crafts_info`) and `mrank`, the economic rank of the setup. BR = `mrank / 3 + 1`. The maximum `mrank` among the players gives the battle BR, and the difference from your `mrank` (0..3) gives the uptier step.

A setup is identified by its vehicles, so changing even one vehicle makes it a new setup. You can give setups your own names directly in the dashboard table.

A session on the dashboard is a run of battles with breaks of no more than 90 minutes between them.

## Limitations

- The replays were last checked with the game version **2.63.0.32** (22 December 2026), only random battles, ground and air. The app shows this version at the top of the dashboard. Newer versions usually work too: a replay holds the version of its format, not of the game, and the app writes a warning to the log when it meets a new one.
- Only replays with a results block can be read. Sometimes the game writes it without player setups; such files are marked as `skipped` (the `files` table).
- The replay format is undocumented and may change with a game update. Once the app is updated to support the new format, restart it and run `python -m wtbr rescan` to read the replays that failed, before the game deletes them.
- The tool only reads files on disk and does not interfere with the game in any way.

## Tests

```bat
python -m unittest
```

The tests use made-up replays and temporary folders, and need no network access. Some of them open the dashboard in Chrome, Edge or Chromium without showing a window, and are skipped if there is none. GitHub runs the tests for every pull request, on Windows and Linux (`.github/workflows/tests.yml`), and checks that `wtbr.exe` can be built (`build.yml`). To also check the parser on your own replays, set the `WTBR_TEST_REPLAYS` environment variable to the replays folder first.

## Releases

The version is not stored in the code, the app and the build take it from git tags such as `v0.1.1`. It is shown on the dashboard next to the title. To make a release, tag an up-to-date `main` and push the tag:

```bat
git tag v0.1.1
git push <remote> v0.1.1
```

GitHub then runs the tests, builds the archive, attests it and makes a draft release with the archive, its `.sha256` file and a list of changes (`.github/workflows/build.yml`). Check the draft on the Releases page and publish it. Nobody else sees it before that. To see the VirusTotal reports first, start the VirusTotal workflow by hand with the tag of the draft.

Publishing starts the VirusTotal scan (`.github/workflows/virustotal.yml`), which adds links to the reports to the release text. To scan a release again, start the workflow by hand on the Actions page with the tag. It needs a VirusTotal API key in the repository secret `VIRUSTOTAL_API_KEY`.

`build.bat` still builds an archive on your own computer, for example to try a change. The build on GitHub also compiles the PyInstaller bootloader, because some antivirus programs distrust the ready-made one. To do the same, install Visual Studio with C++ and set the environment variable `PYINSTALLER_COMPILE_BOOTLOADER` to `1`. An archive built from other code has a longer name: `0.1.1-3-g0fad7f0` is 3 commits after the tag, `-dirty` means uncommitted changes, and `dev` is built without git or tags.

## Code signing policy

The releases are **not signed yet**. It is planned to sign `wtbr.exe` through the SignPath Foundation program for open source projects, once the project is accepted there. This policy will apply to the signed releases:

- Free code signing provided by [SignPath.io](https://about.signpath.io), certificate by [SignPath Foundation](https://signpath.org).
- Only releases built by GitHub Actions from the source code in this repository are signed, and each one is approved by hand.
- Committers and reviewers: [xtprox](https://github.com/xtprox). Changes proposed by anyone else are reviewed before they are merged.
- Approvers: [xtprox](https://github.com/xtprox).

### Privacy policy

The app does not collect any data about you or send your battles, account ID or settings anywhere. Everything it reads from the replays stays in the database on your computer.

By itself it makes only two kinds of requests to the internet, both to GitHub, and each can be turned off.

The first one downloads the lists of vehicle and map names from the War-Thunder-Datamine repository on GitHub, by itself when one of your setups has a vehicle without a name or one of your battles a map without a name (see [Running from source](#running-from-source)) and when you run the `names` command. This request holds no data about you or your battles, but like any web server GitHub sees your IP address, see the [GitHub privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement). To turn the automatic download off, set `names_language = ''` in `config.toml`. The tables then show internal identifiers for vehicles and maps without a name.

The second one asks GitHub at most once a day for the number of the latest release of the app, to tell you on the dashboard when there is a newer one. This request holds no data about you or your battles either, not even the version you have, and GitHub sees your IP address in the same way. To turn it off, set `check_updates = false` in `config.toml`. In versions up to 1.0.4 it was off by default.

## Structure

```
wtbr/
  __main__.py   commands: run, scan, rescan, names
  config.py     config.toml and the defaults
  blk.py        binary BLK (FAT) reader
  replay.py     .wrpl parsing and BR calculation
  db.py         SQLite: files, battles, players, setups, unit_names, map_names, meta
  scanner.py    periodic folder scan
  server.py     HTTP server: / and /api/data, /api/status, /api/locales/<code>, /api/scan, /api/setups/<key>
  unitnames.py  vehicle and map names from the datamine
  releases.py   check for a new release
  i18n.py       dashboard translation loading
  version.py    version of the app from git tags
  locales/      dashboard translations, en.json is the default and the example
  static/index.html  dashboard (no external libraries)
wtbr_exe.py     entry point of wtbr.exe
build_exe.py    builds the Windows version without Python
build.bat       runs build_exe.py and keeps the window open
requirements.txt  needed only by build_exe.py, not by the app
tests/          automated tests, fake_replay.py makes the replays for them
```

## Credits

Vehicle and map names come from [War-Thunder-Datamine](https://github.com/gszabi99/War-Thunder-Datamine) by [gszabi99](https://github.com/gszabi99), a frequently updated dump of the game files. Thank you for keeping it up to date!

## License and disclaimer

The code is under the [MIT license](LICENSE). The license covers this code only, not game files or the vehicle and map names downloaded from the datamine.

This project is not affiliated with or endorsed by Gaijin Entertainment. War Thunder's [terms](https://legal.gaijin.net/termsofservice) (checked on 27 December 2026, last updated on 17 August 2026) do not mention replay files, and do not expressly allow reading them with third-party tools. Some clauses can be read as forbidding it:

- reverse engineering of the game (Terms of Service 4.3.2, EULA 3.2.2);
- collecting data that is not meant to be shown in normal gameplay (EULA 3.2.9);
- using game data for "database creation" without written permission (Terms of Service 4.1). This is listed together with AI training, but the app does keep data from your replays in a database on your computer.

Gaijin has not approved this app, and it is not known how it would apply these clauses. Breaking the terms can lead to restrictions on your game account. You use the app at your own risk.
