# Security policy

## Supported versions

Only the [latest release](https://github.com/xtprox/wt-br-stats/releases/latest) gets security fixes. Please check that the problem still exists there, or in the `main` branch.

## Reporting a vulnerability

Please do not open a public issue or pull request for a security problem. Report it privately on GitHub instead: open the [Security tab](https://github.com/xtprox/wt-br-stats/security) of this repository and choose **Report a vulnerability**, or use [this form](https://github.com/xtprox/wt-br-stats/security/advisories/new). You need a GitHub account.

Please include:

- the version of the app, shown at the top of the dashboard, and whether you run `wtbr.exe` or the source;
- the steps to reproduce the problem;
- what an attacker could do with it.

**Do not attach real replays, databases or logs.** Replays hold the nicknames and account IDs of other players, and the database holds your own account ID. Describe the file, or make one with `tests/fake_replay.py`.

This is a spare time project of one person, so there is no guaranteed response time. The details stay private until a fix is released, and you are named in the advisory if you want to be.

## What counts as a vulnerability

For example:

- a web page or another computer can read or change the data of the dashboard while it runs with the default `host`;
- a replay, a downloaded list of names or a translation file can run code, write files or run scripts in the dashboard;
- the app stores, logs or shows the nicknames, clans or account IDs of other players;
- the app sends data that the [privacy policy](README.md#privacy-policy) does not mention;
- a way to change the releases or the workflows that build them.

These are known and not vulnerabilities:

- The dashboard has no password. By default only your own computer can open it. If you set `host` to another address, anyone who can reach that address can see your statistics and rename your setups.
- `wtbr.exe` is not signed, so Windows SmartScreen may warn about it. Some antivirus programs also report it by mistake. See [Checking a downloaded archive](README.md#checking-a-downloaded-archive) for how to verify a download.

Problems in War Thunder itself should be reported to Gaijin Entertainment, not here.
