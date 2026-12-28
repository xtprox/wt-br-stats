# Dashboard guide

What every selector, chart and table column on the dashboard means. Names are given as in the English version.

- [Main terms](#main-terms)
- [Header](#header)
- [Filters](#filters)
- [Summary tiles](#summary-tiles)
- [Tabs](#tabs)
- [Overview tab](#overview-tab)
- [Your setups tab](#your-setups-tab)
- [Teams tab](#teams-tab)
- [Battles tab](#battles-tab)

## Main terms

**Your BR** is the BR of your whole setup, as recorded in the replay. It is not the BR of the vehicle you spawned in.

**Battle BR** is the highest setup BR among all players in the battle, on both teams.

**Difference** (uptier) is the battle BR minus your BR. It has four possible values:

| Difference | Meaning |
|---|---|
| `0.0` | you are top BR: nobody has a higher setup BR than you |
| `+0.3` | the battle is one step above you |
| `+0.7` | two steps above you |
| `+1.0` | full uptier |

There are no negative values: your own setup is part of the battle, so the battle BR cannot be lower than yours.

**Setup** is your exact set of vehicles for one nation and mode. Changing even one vehicle makes it a new setup.

**Session** is a run of battles with breaks of no more than 90 minutes. A break is counted from the end of one battle to the start of the next.

## Header

| Element | What it does |
|---|---|
| version | version of the app, next to the title. `v0.1.1` is a release, `v0.1.1-3-g0fad7f0` is 3 commits after it, `-dirty` means changed files, `dev` means the version is unknown (no git or tags). After an update restart the app and reload the page to see the new one |
| replays checked with game | the newest game version whose replays this version of the app was checked with. The replay itself does not hold the game version, only the version of its format. If a new battle has an unknown format version, the app still tries to read it and writes a warning to `wtbr.log` |
| connected / no connection | whether the app behind the page responds, checked every 5 seconds. With `no connection` the page shows the last loaded data. Start the app again with `run.bat` and the page reconnects by itself |
| Last file | the last replay file processed |
| checked | when the replays folder was last checked |
| Check replays now | checks the folder at once instead of waiting for the next scheduled check |
| Language | dashboard language. Vehicle names do not change, they are set by `names_language` in `config.toml` |
| Theme | `system` follows the system or browser setting, `light` and `dark` are fixed |
| Colors | colors of the four BR steps in charts and tables: `green to red` (green is `0.0`, red is `+1.0`) or `blue` (light is `0.0`, dark is `+1.0`) |

The browser remembers the language, theme and colors.

A message with a red border appears under the header when there is a problem:

- **Cannot open the replays folder**: the folder in `replays_dir` does not exist or is not accessible. Correct it in `config.toml` and restart the app.
- **Replays could not be read**: the number of replays still in the folder that failed with an error, with the reasons in `wtbr.log`. After a game update this usually means the replay format has changed. Replays the game saved without player setups are not counted, there is nothing to read in them.
- **Battles may be missing**: the game keeps only its last 100 replays. The app found the folder full of new ones and none that it had read before, so the game may have deleted some battles in between. The dates are those of the last replay read before the gap and the oldest one left. They cannot be recovered. **Hide** removes the message in this browser until it happens again.

A message also appears when a newer release of the app is available, with a link to its page. The app looks for one at most once a day, `check_updates = false` in `config.toml` turns this off. **Hide** removes it in this browser until the next release. It also goes away once the app is updated and restarted.

## Filters

Filters apply to everything below them: the tiles, all charts and all tables on every tab. They work together, so a battle has to match all of them.

| Filter | What it selects |
|---|---|
| Mode | `ground`, `air` or `naval`. The mode is determined by the vehicles in your setup: any ground vehicle makes it `ground`, aircraft only makes it `air`. Until you pick one, it is the mode you have played most, because air and ground matchmaking differ too much to mix. Pick `all` to see everything together |
| Setup | battles played with one setup. Only setups with battles in the selected mode are listed. The number in brackets is how many, regardless of the other filters. If the game changed the BR of a setup, the filter covers all its BRs and shows them as a range, for example `14.7-15.3`. The most played setups come first |
| Result | `win`, `loss`, or `no result` (usually battles you left before the end) |
| From, To | battles by start date. Both dates are included |
| Session | one session, listed by the start time of its first battle, newest first. Only sessions with battles in the selected mode are listed, the number in brackets is how many |
| Reset | clears all filters and goes back to your most played mode. The open tab, the chart type and the table sorting stay as they are |

The browser remembers the filters too. If the numbers look too low, check whether a filter is still set.

## Summary tiles

| Tile | Meaning |
|---|---|
| battles | number of battles that match the filters |
| top BR 0.0 | share of battles with a difference of `0.0`: nobody is above you. This is not always a downtier, sometimes all players have the same BR |
| full uptier +1.0 | share of battles with a difference of `+1.0` |
| average uptier | average difference over all battles. `+0.00` means always top BR, `+1.00` means always a full uptier |
| won, at least | share of wins in all battles, including those without a result. The real share can only be higher, see [Results by difference](#results-by-difference) |
| your K/D, others at your BR | your kills per death, and the kills per death of the other players of both teams who had your BR in the same battles. It shows how you do against players with equal setups |

Percentages are rounded, so they may not add up to exactly 100%.

## Tabs

The charts and tables are on four tabs: **Overview**, **Your setups**, **Teams** and **Battles**. The filters and the summary tiles above them apply to all four. The browser remembers the open tab. With the keyboard, move to the tabs with Tab and between them with the left and right arrows.

Hover over any part of a chart to see the exact numbers, or move through the parts with Tab. Esc hides the numbers.

In the uptier by BR, results, setups, missions and enemy nations tables, rows with fewer than 10 battles are gray: their shares say little.

## Overview tab

### Distribution: how far the battle BR is above yours

Shows how often you get each of the four differences. Hovering also shows how many players had the top BR in those battles on average. The **Bars** and **Pie** buttons switch between two views of the same data:

- **Bars**: one bar per difference. The height is the number of battles, and the label above gives the number and the share.
- **Pie**: one slice per difference. The total number of battles is in the center, the numbers and shares are on the right.

### By session

Shows how matchmaking changed from one session to the next, oldest on the left. The filters apply first, then the buttons switch between two views: **Sessions** and **Trend**.

**Sessions**: each column is one session, up to the last 30.

- Every column is 100% high. The colored parts are the shares of each difference within that session.
- The first number under a column is how many battles the session had. Look at it before drawing conclusions: in a session of one battle, one color always fills the whole column.
- Below it is the date of the session as month.day. With more than 12 sessions, only some of the dates are shown.

**Trend**: all battles, however many there are, oldest on the left. Every battle has the same width.

- The colored areas are the shares of each difference, always 100% together. To smooth out chance, each point is calculated from 30 battles: the one at that point and the 29 before it. They change slowly, so a sudden change in matchmaking shows with a delay.
- The areas start at the 10th battle, because the shares of fewer battles are mostly chance. Until the 30th they cover the battles so far.
- The dashed lines are the borders of the areas for all battles together. Compare the areas with them to see whether a period was better or worse than usual.
- The strip below has one stripe per battle in the color of its difference. It shows streaks.
- The dates mark where a session starts. Only those that fit are shown, with the year if the battles are from different years.
- Hovering shows the battle and the shares at that point. The number of battles before it grows to 29 at the start of the chart and then stays the same. With the keyboard, move to the chart with Tab and between the battles with the left and right arrows, Home and End.

Air and ground battles, or setups with different BRs, are matched differently. If you switched between them, the trend shows that too, so select one mode or setup to see only the matchmaking.

### Uptier by your BR

Shows whether some BRs are uptiered more often than others. One row per BR you played at, all setups with that BR together. With the Mode filter set to `all`, each mode has its own rows. The bar shows the shares of the four differences, the other columns are the same as in the [Setups table](#setups-table).

Matchmaking also changes with the day and the players online, so a BR you played only on one or two evenings says little even with 10 or more battles.

### Results by difference

Shows whether a higher battle BR costs you wins. One row per difference, and the last row is all battles together.

| Column | Meaning |
|---|---|
| Won, Lost, No result | battles with each outcome and their share of all battles in the row. The bar shows the same shares |
| Range | how far chance alone can move the share of wins with this many battles (95% interval), also drawn as a thin line on the bar. If the ranges of two rows overlap a lot, the difference between them may be random. It covers only chance, not the wins missing because you left early |
| K/D | kills per death: all your kills divided by all your deaths. For battles you left early it covers only the time until you left |
| Median place | your place in your team by score: half of the battles were better, half worse. 1 is the best score in the team. For battles you left early it is the place at that moment |

A replay has no result if you left the battle early. Those battles are often lost ones, so a win rate without them would be far too high. That is why the shares are always of all battles: the share of wins is the lowest possible value, and the wins and battles without a result together are the highest possible one.

With few battles the shares jump a lot, so look at the number of battles before drawing conclusions. The Result filter applies here too, with it set the shares say nothing.

## Your setups tab

### Setups table

One row per setup, the most played first. If the game changed the BR of a setup, it has a row for each BR you played it at. The numbers cover only the battles that match the filters.

| Column | Meaning |
|---|---|
| Setup | nation and BR of the setup |
| Name (editable) | your own name for the setup. Type it and press Enter or click elsewhere to save. It is then used in the Setup filter and the battles table, for all BRs of the setup. If it could not be saved, a message appears under the field, press Enter to try again. Clear the field to go back to the automatic name |
| Battles | number of battles with this setup |
| 0.0, +0.3, +0.7, +1.0 | battles with each difference: the number and its share of this setup's battles |
| Avg. uptier | average difference for this setup |
| Won | battles won and their share of all battles in the row. The real share can only be higher, see [Results by difference](#results-by-difference) |
| K/D | kills per death: your kills divided by your deaths |
| Vehicles | all vehicles in the setup with their BR, highest first. Rows with an older BR of the setup list the vehicles without BRs, only the latest ones are stored |

### Your numbers

Your average, highest and total numbers over the battles that match the filters. Only battles where all of them are known are counted, the note above the table says how many: assists, zone captures, evaded missiles and intercepted projectiles were not stored by older versions of the app.

## Teams tab

### Top BR players by team and Invited squads by team

Did the matchmaker favor one side, and did it matter? Each table splits the battles into three groups: your team had more of these players, both had the same number, or the enemy had more. The columns are the same as in [Results by difference](#results-by-difference).

- **Top BR players**: players whose setup BR is the highest in the battle. You are counted too.
- **Invited squads**: players in squads they made themselves. Squads the matchmaker put together automatically are not counted. On the scoreboard in the game, invited squads have a filled badge and automatic ones only an outline. Battles saved by older versions of the app are left out if their replays were already gone.

### Players by BR

Shows how many players had each setup BR, in all battles that match the filters. Both teams are counted, including you. Your BR is green, higher ones are red and lower ones gray. With the blue colors, your BR is light blue and higher ones are dark blue. Hovering also shows the average number of players per battle.

The last number is the kills per death of the players with that BR, without your own kills and deaths. It shows how much a higher BR helps. On a narrow screen it is only in the tooltip. The replay has no BR of the vehicle used, only of the whole setup.

This tells a real downtier from a battle of equals. With a difference of `0.0` you are top BR either way, but the other players can be anywhere from your BR to 1.0 below it.

If your BR was not the same in all these battles, the rows show the difference from your BR instead: `+0.3` is one step above you, `-1.0` is a full step of 1.0 below you. This also happens with a single setup if the game changed its BR. Use the date filters to look at one BR only.

### Enemy nations

The same numbers as in the [Setups table](#setups-table), grouped by nation in the enemy team. The nations with the most battles come first.

An enemy team usually mixes several nations, and a battle counts for each of them. The numbers in the Battles column therefore add up to more than your total.

| Column | Meaning |
|---|---|
| Nation | a nation that had at least one player in the enemy team |
| Avg. players | how many enemies played this nation on average, in the battles where it was present. A low number means it was usually only a small part of the team |

### Vehicles in enemy setups

The 50 vehicles that the enemy team had most often in the battles that match the filters. Aircraft in the setups of ground battles are counted too.

The replay holds the whole setup of each player, not which vehicles they used. A vehicle in this table was available to the enemy, you may not have met it in battle.

| Column | Meaning |
|---|---|
| Battles | battles where at least one enemy had the vehicle in the setup |
| Share of battles | the same as a share of all battles that match the filters |
| Avg. players | how many enemies had it on average, in the battles where it was present |

## Battles tab

### Missions and maps

The same numbers as in the [Setups table](#setups-table), grouped by mission type. The types with the most battles come first. Click one to show or hide its maps, the browser remembers the open ones. If all battles have the same type, its maps are always shown. Most maps have only a few battles, so look at the number of battles before drawing conclusions.

| Column | Meaning |
|---|---|
| Mission | `Domination`, `Conquest` or `Battle` for ground battles, `Air battle` for air battles without respawns, `Other` for everything else. It is taken from the end of the internal mission name |
| Map, under its mission | name of the map in the language of the vehicle names, `names_language` in `config.toml`. The winter variant of a map is a separate row. A map without a known name has its internal name from the game files, for example `poland` |

### Battles table

One row per battle, newest first by default. Click a column header to sort by it, click again to reverse the order (or use Tab and Enter). Hover over a row to see the name of its replay file.

The table shows the first 200 battles. **Show more** at its end adds the next 200. After a filter change it starts with 200 again. Sorting always covers all battles that match the filters, not only the ones shown.

| Column | Meaning |
|---|---|
| Date | when the battle started. The date in the name of the replay file is later: the game saves the replay after the battle |
| Map | name of the map, the same as in [Missions and maps](#missions-and-maps) |
| Mode | `ground`, `air` or `naval`, the same as in the filter |
| Setup | your setup: its own name if you gave it one, otherwise the nation, BR and first three vehicles. Hover over a long name to see all of it |
| Your BR | BR of your setup |
| Battle BR | the lowest and the highest setup BR among all players, for example `10.3-11.3`. Sorting uses the highest |
| Difference | the highest battle BR minus your BR |
| Players above | how many players had a higher setup BR than you, out of all players in the battle |
| Top BR players | how many players had the highest setup BR, out of all players in the battle. Hover over the number to see how many players had each BR |
| Result | `win`, `loss`, or `-` if the replay has no result, usually because you left before the end |
| Kills | your air, ground and naval kills together |
| Deaths | your deaths |
| Place | your place in your team by score, out of all players in it |

#### Export CSV

The button above the table saves all battles that match the filters, also the ones not shown yet, in the current order to a `.csv` file. It has more columns than the table: the session, internal name of the map (`map`, next to `map_name`), mission, all vehicles of the setup, score, assists, zone captures, evaded missiles, intercepted projectiles, top BR players and players in invited squads of each team, time played in seconds, the version of the replay format and the replay file name. Column names and values are always in English, except for your own setup names and the names of vehicles and maps.

The file uses commas between columns and a dot in decimal numbers. If Excel puts everything in one column or turns BR values into dates, import the file with Data > From Text/CSV and choose the comma as the delimiter and an English locale.

#### Reading "Players above" and "Top BR players"

`12 / 32` means that 12 of the 32 players in the battle had a higher setup BR than you. Both teams are counted, so the 12 can include your teammates, and the 32 includes you. `0 / 32` means you were top BR.

This shows how heavy an uptier was. With the same difference of `+1.0`, `3 / 32` means only a few players were above you, while `25 / 32` means most of the battle was.

"Top BR players" counts only those at the very top. If 20 players were above you in a `+1.0` battle but only 3 had the top BR, the other 17 were at most `+0.7` above you. With a difference of `+0.3` both numbers are the same. With `0.0` you are one of the top BR players yourself, so a low number means few others shared the top with you.
