<img src="icon.svg" alt="" width="64" align="right">

# footprint-ai

<!-- footprint-ai:start -->
[![AI footprint](.footprint-ai/badge.svg)](.footprint-ai/SUMMARY.md)
<!-- footprint-ai:end -->

How many tokens an AI coding assistant used on your repository, and a rough,
reproducible estimate of the energy, CO₂ and water behind them.

It reads [Claude Code](https://claude.com/claude-code)'s session files on your
machine (only the token counts, never the conversations), applies stated
per-token assumptions, and takes the grid's carbon intensity from
[Our World in Data](https://ourworldindata.org/grapher/carbon-intensity-electricity).
One Python file, no dependencies. A window for all your repositories is optional: [The app](#the-app).

```
$ python3 footprint_ai.py ~/code/myrepo --compare FRA,World
footprint-ai 0.3.0 · method v2 · coefficients db379fa81fe6
9,690 replies, 2026-11-24 to 2026-12-22

Tokens
  fresh input               20,212
  cache writes          29,920,384
  cache reads        2,625,459,956
  output                 8,887,243
  total              2,664,287,795

Estimate (grid: United States 2025, 384 g CO2/kWh)
                       low     central        high
  energy kWh           6.8        30.4         185
  CO2 kg               2.6        11.7        71.3
  water L              9.0         110       1,116
  CO2 kg              0.28         1.3         7.7   if on France's grid (41 g, 2025)
  CO2 kg               3.1        13.9        85.0   if on World's grid (458 g, 2025)

Central case, roughly
  68.6 km in an average petrol car
  5,073 km by high-speed train in France (TGV)
  0.22 (1 in 4) one-way flights Paris–London, one passenger (≈344 km)
  304 kettles of 1 L boiled
  55.2 washing-machine cycles (their electricity)
  11.5 minutes under a standard shower head
  1.4 baths
  ...
```

(A month of daily work on one app; your numbers will differ.)

## Install

On Ubuntu 24.04 or newer, Debian 13 or newer, and systems based on them: download `footprint-ai_…_all.deb` from the
[latest release](https://github.com/GluonTools/footprint-ai/releases/latest) and open it with your software installer, or:

```sh
sudo apt install ./footprint-ai_*_all.deb
```

It adds [the app](#the-app) to the app menu and the `footprint-ai` command. To update, install the newer file the same way.
Anywhere else, run it from a clone:

## Run it

You need Python 3.9 or later, and to have used Claude Code on the repository you measure. Nothing else.

```sh
git clone https://github.com/GluonTools/footprint-ai.git
cd footprint-ai
python3 footprint_ai.py /path/to/your/repo
```

With no folder given, it measures the folder you run it from:

```sh
cd /path/to/your/repo
python3 /path/to/footprint-ai/footprint_ai.py
```

To have a `footprint-ai` command everywhere, install it (from the cloned folder):

```sh
pipx install .        # or: pip install .
footprint-ai --compare FRA,World --by month
```

A few common runs:

```sh
python3 footprint_ai.py ~/code/myrepo --country FRA          # CO2 on France's grid
python3 footprint_ai.py --all --by project                     # every project on this machine
python3 footprint_ai.py ~/code/myrepo --since 2026-01-01 --by month
python3 footprint_ai.py ~/code/myrepo --json > footprint.json  # for a script or a dashboard
```

| Option | |
|---|---|
| `REPO ...` | folders Claude Code was started in (default: the current one) |
| `--all` | every project on this machine |
| `--subdirs` | also sessions started in subfolders of the given folders |
| `--since 2026-01-01`, `--until …` | a period |
| `--by month\|day\|session\|model\|project` | a breakdown |
| `--country FRA` | the grid used for CO₂: an ISO code or an Our World in Data name (default `USA`) |
| `--compare FRA,DEU,World` | the CO₂ on other grids, for comparison |
| `--year 2023` | the grid's year (default: the latest available) |
| `--grid 250` | your own carbon intensity in g CO₂/kWh (no download) |
| `--offline` | never download (uses the cached grid data, or `--grid`) |
| `--coefficients my.json` | your own assumptions (copy `coefficients.json`) |
| `--json` | machine-readable output |
| `--update` | keep the counts in the repository (ledger, badge, README block): see below |
| `--from-ledger` | use only the ledger, no sessions (another machine, CI) |
| `--check` | with `--update`: write nothing, exit 1 if out of date (CI) |
| `--ledger PATH`, `--no-readme`, `--stage`, `--quiet` | where the ledger goes; leave the README alone; `git add` what was written; say nothing |
| `--install-hook` | add a git pre-commit hook that runs `--update --stage` (`--hook-branch main`: only there) |
| `--detail summary\|sessions` | a new ledger's form (default `summary`) |
| `--also OLD_PATH` | also count the sessions recorded under the repository's former place |
| `--machine NAME` | this machine's name in a summary ledger |
| `--track`, `--untrack` | put the given repositories on the list to keep up to date, or take them off: [Several repositories](#several-repositories-at-once) |
| `--update-all` | `--update` for every repository on the list |
| `--overview` | every repository's numbers and the total; writes nothing |
| `--look-in FOLDER` | also show the repositories inside this folder |
| `--claude-dir` | Claude Code's folder (default `$CLAUDE_CONFIG_DIR` or `~/.claude`) |

The only network access of the command and the hooks is the Our World in Data CSV (about 170 kB), cached
for 30 days in `~/.cache/footprint-ai/`. Nothing about you or your code is sent.

## Keep it in your repository

```sh
python3 footprint_ai.py --update /path/to/your/repo
```

This writes three things in the repository, to commit with it:

- **`.footprint-ai/ledger.json`**: what was counted, so the history survives sessions being deleted and is shared by everyone who works on the repository. It comes in two forms, chosen when it is first written:
  - **Summary (the default).** Per machine: its token totals per model, the number of replies, and a checkpoint.
    - `through` is the time of the last reply that machine counted. Its next run adds only the replies after it, so nothing is counted twice and nothing is lost when sessions are deleted.
    - `digest` is a hash chain of what it counted: each run hashes the previous digest with the replies it adds. Two copies of a ledger with the same digest for a machine counted the same things.
    - A machine is named by a hash of its host name, home folder and network address: stable, saying nothing about it (or `--machine laptop`).
    - No sessions, no days: the only time in it is each machine's checkpoint.
  - **Per session** (`--detail sessions`): the counts per session and model, with each session's first and last day. Sessions deleted from a machine stay, and sessions found again are merged (counts only grow). It allows breakdowns by month or session from the ledger alone, and says when you worked.
  - In both, usage it can't see (claude.ai chats, another assistant, the API) can be added by hand under `"manual"`: `{"label": "design chats", "date": "2026-03-01", "model": "…", "input": 0, "cache_write": 0, "cache_read": 0, "output": 120000}`.
  - The last estimate is kept in it too, with the grid, the method version and the coefficients' hash.
  - A repository that moved: `--also /its/old/path` counts the sessions recorded under its old place as well (repeatable). Give it to `--install-hook` too, and the hook keeps it.
- **`.footprint-ai/badge.svg`**: a badge (![badge](docs/badge-example.svg)) drawn by the tool, not by a badge service.
- **`.footprint-ai/SUMMARY.md`**: what the badge stands for: the tokens, the energy, CO₂e and water as low / central / high, the grid, the method version and the date.
- **A block in your README**, between `<!-- footprint-ai:start -->` and `<!-- footprint-ai:end -->`: the badge, linking to the summary.
  - The block doesn't change when the numbers do, so branches never conflict on it.
  - The first time, it goes under the README's first `#` heading. Move it where you like (next to your other badges); later updates replace only what is between the markers.
  - `--no-readme` leaves the README alone.

Run it again whenever you like; when nothing changed, nothing is rewritten.

### After every commit or session

Your sessions are only on your machine, so the counting has to happen there.

- **A git hook**: `python3 footprint_ai.py --install-hook /path/to/your/repo` adds a `pre-commit` hook. Each commit, on any branch, then updates the ledger, badge and summary and adds them to the commit (`--hook-branch main`: only on commits to main).
  - It also sets up a **merge driver**: `.gitattributes` (commit it) names it for the three generated files, and the clone's git config says what runs it.
  - When two branches both updated the footprint, merging them keeps, per machine, the side that counted further. That side includes the other's count, since counting is per machine, not per branch. The badge and summary keep the side with more tokens. So merges never conflict on them.
  - Each clone that commits runs `--install-hook` once. A clone without the driver merges these files as plain text, and may have to re-run `--update` after a conflict.
  - It never blocks a commit: if something goes wrong, it says so and the commit goes on.
  - An existing hook is never replaced (it tells you the line to add).
- **Or a Claude Code hook**, updating after each session. In the repository's `.claude/settings.json`:

  ```json
  {
    "hooks": {
      "SessionEnd": [
        { "hooks": [ { "type": "command", "command": "python3 /path/to/footprint-ai/footprint_ai.py --update --quiet \"$CLAUDE_PROJECT_DIR\"" } ] }
      ]
    }
  }
  ```

### Several repositories at once

Instead of (or as well as) a hook in each repository, keep a list and update them all when you decide to:

```sh
footprint-ai --track ~/code/one ~/code/two   # put them on the list
footprint-ai --update-all                    # their ledger, badge, summary and README block
footprint-ai --overview                      # each one's numbers, and the total
```

- **Only repositories on the list are written to**, and nothing is ever committed: the changes wait for your next commit. A repository in the middle of a merge or rebase is skipped.
- **Other places where you used Claude Code** are found from its sessions and shown, never changed. `--look-in ~/code` also shows the repositories in a folder that have no sessions here.
- **It works together with the hook.** The ledger says up to which reply this machine has counted, so whichever runs second adds only what is new.
- **A repository's own options** (`--also`, `--machine`, `--detail`, `--country`, `--ledger`, `--no-readme`) given with `--track` or `--install-hook` are kept in its clone's git config (`footprint-ai.*`, never committed). The hook, `--update` and `--update-all` all use them. If the repository moved, give `--also` before its first update.
- **The total** adds the tracked repositories' whole ledgers (all their machines, and what was added by hand) to this machine's sessions elsewhere. Usage added by hand that describes sessions still on this machine, in another folder, counts twice; the overview says when that is possible.
- The list is in `~/.config/footprint-ai/repositories.json`.

### The app

The same list in a window: the total, each repository's numbers and state, **Update all**, and a switch to track what was found.
The total and each repository are also shown as everyday things (kettles, showers, km by car), in one colour per kind of number:
purple for tokens, brown for CO₂e, amber for energy, blue for water. Hover over one for its exact meaning and source.

With [the package](#install) it is in the app menu. From a clone:

```sh
sudo apt install python3-gi gir1.2-adw-1     # Ubuntu 24.04 or Debian 13, or newer
python3 footprint_window.py
```

Opening it updates the tracked repositories; turn that off with **Update When Opened** in the menu.
A repository whose commit hook runs another copy of footprint-ai (a clone, before you installed the package) has a warning in the list: **Old hook**, **Hook broken** (that copy is gone) or **Other hook** (not older, but not this one). Its page has an **Update hook** button, which makes it run this one.

It does the same for the [GitHub check](#in-ci-tests-releases-pushes): **Old check** or **Other check** says that a workflow is pinned to another commit or release than this copy's, and the button (**Update check**, or **Update hook and check** for both) pins it to this one. You commit the change. A workflow that uses `v1` needs none.

Once a day, the app asks GitHub for the number of the latest version, and says when there is a newer one. It sends nothing about you
and installs nothing. Turn it off with **Check for New Versions** in the menu.

`footprint-ai-app` is the same window when installed with pip (`pip install ".[app]"`, which builds PyGObject).

### In CI (tests, releases, pushes)

A CI machine has none of your sessions. It can't count, but it can **check** that the committed numbers agree with each other, without writing anything:

```yaml
# .github/workflows/footprint.yml
name: AI footprint
on: [push, pull_request]
permissions:
  contents: read
jobs:
  footprint:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: GluonTools/footprint-ai@v1
```

`v1` is a tag that moves forward with each release, so the workflow doesn't need changing. To run only code you have looked at, pin a commit instead (`@<sha>`) and move it yourself, or with the app's **Update check**.

It checks the numbers, not the wording, so a newer footprint-ai writing the summary differently doesn't fail it:

- the ledger's counts add up to the total it was estimated for, and the energy, CO₂e and water follow from them (if it was estimated with other coefficients than the check's, it says so and skips this);
- the badge and `SUMMARY.md` were made for that same total (each has its token count in a comment);
- the README has its block (unless the ledger was written with `--no-readme`).

The ledger says which version of footprint-ai wrote it. A check that is older and finds something wrong says so, and to update the check first.

The same check anywhere else: `python3 footprint_ai.py --from-ledger --update --check .` (exit 1 when out of date).

- It uses the grid the ledger was estimated with, so a new year of grid data doesn't fail it.
- Without `--from-ledger`, on your machine, it also fails if there are replies the ledger doesn't count yet.
- `--from-ledger --update` without `--check` rewrites the badge and README from the ledger (e.g. with new coefficients). A CI job doing that and committing would need write access to the repository: prefer doing it locally.

## Security and privacy

- **What it reads:** only the `usage` numbers of each reply in `~/.claude/projects/<this repo>/` (`--overview` and the app: of every project, and the folder its sessions were started in, to name it). The conversations' words are never read into the results, and a test checks they never come out.
- **What it writes in your repository:** by default, per machine, a hashed name, token totals per model, a reply count, the time of the last reply counted and a hash chain. With `--detail sessions`: session ids (random), model names, token counts and days. It never writes prompts, code, file paths or your user name. Look at `.footprint-ai/ledger.json` before you commit it the first time.
  - What it still says: how much, and (summary) when each machine last counted, or (per session) on which days you worked.
  - If even that is too much for a public repository, keep the ledger out of it (`--ledger ~/somewhere/ledger.json`, `--no-readme`).
- **Network:** one download, the public Our World in Data CSV; and the app (never the command or the hooks) asks GitHub once a day for the latest version, unless turned off. Nothing about you, your code or your numbers is sent anywhere; the badge is a file in your repository.
- **The hooks run this script with your user's rights.** Install it from a copy you trust. The GitHub Action's `v1` tag moves with releases; pin a commit (`@<sha>`) if you don't want its code to change without you. The action needs no secrets and only `contents: read`. Its one input is passed through an environment variable, not pasted into the shell.
- **One standard-library Python file** does the counting: easy to read before running, no dependencies to trust. The list is a second one (`footprint_repos.py`), and only the window needs GTK.

## Method

### The formulas

For each scenario (low, central, high), with the tokens of each kind counted:

```
server energy (Wh)  = Σ over kinds  tokens × Wh per token
energy (kWh)        = server energy × PUE / 1000
CO₂e (kg)           = energy × grid intensity (g/kWh) / 1000
water (L)           = server energy / 1000 × on-site L/kWh  +  energy × off-site L/kWh
an everyday thing   = the amount it is compared with ÷ its "per"
```

- **Tokens** come from Claude Code's session files,
  `~/.claude/projects/<the project's path, with / as ->/*.jsonl` (subagents in
  subfolders). Each reply records its fresh input, the input written to the
  prompt cache, the input read from the cache, and its output. A reply spans
  several lines repeating the same usage, so replies are counted once by message
  id. **These counts are exact.**
- **Grid intensity** is Our World in Data's (from Ember and the Energy
  Institute), for the country and year chosen. Where the provider's data centres
  are, and what electricity they buy, is not public: the default is the US grid,
  and `--compare` shows the spread.
- **Water** follows Li et al.: cooling water is counted per kWh the servers use,
  the power plants' water per kWh the data centre draws (servers and overhead).
- **Low / central / high** take the low, central or high value of every
  assumption at once, so the range is wide on purpose (about 30× from low to high).
  Read the range, not the central figure alone.

### Where each number comes from

Every value is in `coefficients.json`, with its basis written beside it.

| Number | low | central | high | Where it comes from |
|---|---|---|---|---|
| Output, Wh per token | 0.0002 | 0.0006 | 0.003 | **central:** Epoch AI (2025) estimates ≈ 0.3 Wh for a typical GPT-4o reply of 500 output tokens (100B active parameters, H100 GPUs at 10 % utilisation drawing 70 % of 1,500 W): 0.0006 Wh per token. **low/high:** judgment: more efficient serving (Google reports 0.24 Wh for a whole median Gemini prompt, 2025), or larger models and older hardware (5× central). |
| Fresh input, Wh per token | 0.00005 | 0.0002 | 0.0004 | **central:** Epoch AI: a 10k-token input with a 500-token reply ≈ 2.4 Wh; minus the reply's 0.3 Wh, 0.0002 Wh per input token. **high:** Epoch's 100k-token input, ≈ 40 Wh: 0.0004 Wh per token (reading an input costs more than linearly with its length). **low:** judgment. |
| Cache write, Wh per token | 0.0000625 | 0.00025 | 0.0005 | Fresh input × 1.25: the ratio of Anthropic's prices for cache writes and input. **A price ratio, not a measured energy.** |
| Cache read, Wh per token | 0.000001 | 0.000005 | 0.00003 | **Judgment: nothing is published.** A cached context skips the input cost above, but it is still read from GPU memory at every output step. An order of magnitude: a 70B-class model keeps ≈ 330 kB per token of context; read at each of ≈ 900 output steps per reply, at ≈ 4 pJ per bit, that is ≈ 3 × 10⁻⁶ Wh per cached token for the reads alone, ≈ 2 × 10⁻⁵ Wh counting the GPUs' whole power while they happen. Models that compress their cache would use less. |
| PUE | 1.09 | 1.17 | 1.54 | **low:** Google's fleet, 2025. **central:** Microsoft's US data centres (as used by Li et al., Table 1). **high:** the global average in the Uptime Institute's 2025 survey. Epoch's power per GPU already includes some overhead, so the central case counts a little of it twice. |
| On-site water, L per server kWh | 0.01 | 0.55 | 1.63 | Li et al. (2025), Table 1, Microsoft's reported cooling water: Nordic sites, the US average, Arizona. |
| Off-site water, L per kWh | 1.3 | 3.14 | 4.96 | Li et al., Table 1, water consumed by the power plants: Texas, the US average, Arizona (hydro-heavy grids reach 9.5; Li et al. call 3.14 conservative). |
| Grid, g CO₂e per kWh | | 384 | | Our World in Data, the chosen country and year (default: United States, latest year). |

**Checks against published per-prompt figures.** A short chat (1,000 input,
500 output tokens) comes out at 0.16 / 0.59 / 2.9 Wh. That range contains
Google's 0.24 Wh for a median Gemini prompt and Epoch's ≈ 0.3 Wh for a typical
GPT-4o query (a test keeps it so).

**What matters most.** In coding sessions an agent re-reads its whole context at
each step, so 95–99 % of the tokens are cache reads. Their per-token value is the
least known number here, and it drives about half of the total.

### A worked example

The tokens of a month building one app (GluonSlides, to 2026-12-22), central case:

| Kind | Tokens | × Wh per token | = kWh |
|---|---|---|---|
| fresh input | 20,202 | 0.0002 | 0.004 |
| cache writes | 29,915,921 | 0.00025 | 7.48 |
| cache reads | 2,624,825,949 | 0.000005 | 13.12 |
| output | 8,885,647 | 0.0006 | 5.33 |
| **servers** | | | **25.94** |

- Energy: 25.94 kWh × PUE 1.17 = **30.3 kWh**.
- CO₂e on the US grid: 30.3 kWh × 384.4 g/kWh = **11.7 kg**.
- Water: 25.94 × 0.55 L (cooling) + 30.3 × 3.14 L (power plants) = 14.3 + 95.3 = **110 L**.
- So, for example: 11.7 kg ÷ 0.17 kg/km = 69 km by petrol car; 30.3 kWh ÷ 0.1 kWh = 303 kettles; 110 L ÷ 80 L = 1.4 baths.

## Comparing results

Every report starts with the method version and a hash of the coefficients
file. Two results with the same version and hash were computed the same way, so
they can be compared (between people, repositories or months), even though the
absolute numbers stay uncertain.

To use better numbers (for example from a provider's disclosure), copy
`coefficients.json`, change it, and pass it with `--coefficients`. The report
then shows a different hash. `model_scale` gives different models different
weights (e.g. `{"*haiku*": 0.3}`); it is empty by default, as there is no
public per-model data.

## Everyday comparisons

The report and `SUMMARY.md` translate the numbers into things people know. They
are in `equivalents.json`, each with its value and its source (checked
2026-12-22). They give a sense of scale, not a measurement.

| Compared with | One of them takes | Source |
|---|---|---|
| km in an average petrol car | 0.17 kg CO₂e | DEFRA 2022 conversion factors (170 g/km), via [Our World in Data](https://ourworldindata.org/grapher/carbon-footprint-travel-mode) |
| km by TGV (France) | 0.0023 kg CO₂e | ADEME Base Empreinte, via [impactco2.fr](https://impactco2.fr) (2.3 g per passenger-km) |
| one-way flight Paris–London, one passenger | 52 kg CO₂e | DEFRA 2022 short-haul, with high-altitude warming: 151 g per passenger-km × 344 km |
| one-way flight Paris–New York, one passenger | 860 kg CO₂e | DEFRA 2022 long-haul, with high-altitude warming: 148 g per passenger-km × 5,840 km |
| kettle of 1 L boiled | 0.1 kWh | physics: 4.186 kJ/(kg·K) × 85 K = 356 kJ |
| smartphone charge | 0.019 kWh | [US EPA, greenhouse gas equivalencies](https://www.epa.gov/energy/greenhouse-gas-equivalencies-calculator-calculations-and-references) |
| washing-machine cycle (electricity) | 0.55 kWh | [European Commission](https://energy-efficient-products.ec.europa.eu/product-list/washing-machines_en): 96 kWh a year, 174 cycles a year (2020) |
| km in an electric car | 0.191 kWh | [EV Database](https://ev-database.org/cheatsheet/energy-consumption-electric-car), real-world average |
| minute under a standard shower head | 9.5 L | [US EPA WaterSense](https://www.epa.gov/watersense/showerheads): 2.5 gallons a minute |
| washing-machine cycle (water) | 36 L | European Commission, as above (2020) |
| bath | 80 L | [Waterwise](https://www.waterwise.org.uk/how-to-save-water/) |

Add or change them freely: they are kept apart from `coefficients.json`, so they
don't change the estimate or its hash. Each says what it is compared with
(`kg_co2`, `kwh` or `water_l`), how much one takes (`per`), and its `source`; `icon` and `short` are what the app shows.

## Limits

- Only Claude Code's local session files: not claude.ai, the API used directly, or other assistants (see the [roadmap](#roadmap)).
- Sessions deleted before they reached a ledger, or never on a machine that runs it, are not counted. With the ledger, each person's sessions are added as they run it. Sessions outside the tracked repositories are in the total only while Claude Code keeps them.
- The energy per token is the weak link; the token counts are exact.

## Roadmap

Wanted eventually, not started:

- **Other AI providers, not only Claude (planned for 0.4.0).** What matters is the tool, not the company behind the model: each assistant that keeps token counts on your machine would get its own reader. The formats below come from other projects' documentation, and have to be checked against real files first.

  | Usage | Possible? | What is known |
  |---|---|---|
  | OpenAI, through Codex CLI | yes, first | `~/.codex/sessions/**/rollout-*.jsonl` (or `CODEX_HOME`): [token counts](https://tokenuse.app/docs/development/tools/codex/), and the folder of each session |
  | DeepSeek and others, through OpenCode | yes, second | `~/.local/share/opencode/opencode.db` (SQLite): one reader for many providers, but its [tables changed](https://github.com/robinebers/openusage/pull/1243) between versions 1 and 2 |
  | Gemini CLI, Copilot CLI and others | probably | [ccusage](https://ccusage.com/guide/) reads about 20 tools |
  | Chat websites, the APIs used directly | by hand only | no known local record that says which repository it was for |

  To solve:
  - **What was already counted.** A summary ledger keeps one "counted through" date per machine. Each tool needs its own, or its sessions from before that date would be skipped.
  - **The same kinds of tokens.** Codex includes the cached tokens in its input: they have to be taken out. OpenCode gives reasoning apart from output: it has to be added.
  - **Nothing counted twice.** Codex repeats counts within a session, and a forked session may contain its parent's; OpenCode can keep the same message in both its old and new tables.
  - **Which repository.** From the folder each session says it ran in, as the files aren't sorted by project.
  - **Privacy, as now.** Only counts, models, dates and folders are read into the results, databases are opened read-only, and a test checks that the conversation never comes out.
  - **Energy.** The coefficients are the same for every model, so totals would be useful but comparing providers would not. Where there are published figures for a model, they would go in `model_scale` in `coefficients.json`.
- **Cloud sessions, if it turns out to be possible.** Sessions that ran on a provider's servers leave no file here, so they would have to be asked for. It depends on the provider offering the token counts, and on a way to tell which repository a session belongs to. It would be off by default, since it means signing in and one more network access, and it would ask only for counts, never conversations.

Until then, usage from elsewhere can be added by hand, under `"manual"` in the [ledger](#keep-it-in-your-repository).

## Sources

- J. You, Epoch AI, [*How much energy does ChatGPT use?*](https://epoch.ai/gradient-updates/how-much-energy-does-chatgpt-use) (2025-02-07): ≈ 0.3 Wh per typical GPT-4o query (500 output tokens); ≈ 2.4 Wh with a 10k-token input, ≈ 40 Wh with 100k.
- Google, [*Measuring the environmental impact of AI inference*](https://cloud.google.com/blog/products/infrastructure/measuring-the-environmental-impact-of-ai-inference) (2025-08-21): median Gemini Apps text prompt 0.24 Wh, 0.03 g CO₂e, 0.26 mL water.
- P. Li, J. Yang, M. A. Islam, S. Ren, [*Making AI Less "Thirsty": Uncovering and Addressing the Secret Water Footprint of AI Models*](https://arxiv.org/abs/2304.03271), arXiv 2304.03271 v5 (2025): Table 1 (PUE, on-site WUE and off-site EWIF by location).
- Google, [data centre efficiency](https://datacenters.google/efficiency/): fleet PUE 1.09 (2025); Uptime Institute, *Global Data Center Survey 2025*: average PUE 1.54 (as cited there).
- Our World in Data, [*Carbon intensity of electricity generation*](https://ourworldindata.org/grapher/carbon-intensity-electricity) (data from Ember and the Energy Institute).
- Everyday comparisons: the table above and `equivalents.json`.

## Tests

```sh
python3 -m unittest discover -s tests
FOOTPRINT_GUI_TESTS=1 dbus-run-session xvfb-run -a python3 -m unittest discover -s tests   # the window too, off screen
python3 packaging/build_deb.py --check   # build the .deb in dist/, and open what is in it, off screen
```

To release: change the version in `pyproject.toml` and `footprint_ai.py`, and the notes in `packaging/RELEASE_NOTES.md`, then push a
tag such as `v0.3.0`. The `v1` tag, the one the GitHub check is used by, then moves to it by itself (not for a pre-release such as
`v0.4.0-rc1`). A release that would break the workflows that use `v1` needs a `v2`: change the tag in `release.yml` first.

## Licence

GNU General Public License, version 3 or (at your option) any later version: see [LICENSE](LICENSE). You may use, study, share and change it; versions you distribute must stay under the same licence.
