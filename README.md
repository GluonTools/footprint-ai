# footprint-ai

How many tokens an AI coding assistant used on your repository, and a rough,
reproducible estimate of the energy, CO₂ and water behind them.

It reads [Claude Code](https://claude.com/claude-code)'s session files on your
machine (only the token counts, never the conversations), applies stated
per-token assumptions, and takes the grid's carbon intensity from
[Our World in Data](https://ourworldindata.org/grapher/carbon-intensity-electricity).
One Python file, no dependencies.

```
$ python3 footprint_ai.py ~/code/myrepo --compare FRA,World
footprint-ai 0.1.0 · method v1 · coefficients d53cd28901a9
9,572 replies, 2026-11-24 to 2026-12-22

Tokens
  fresh input               19,958
  cache writes          29,708,787
  cache reads        2,602,031,324
  output                 8,772,133
  total              2,640,532,202

Estimate (grid: United States 2025, 384 g CO2/kWh)
                       low     central        high
  energy kWh           5.2        27.2         162
  CO2 kg               2.0        10.5        62.2
  water L              3.1        62.5         809
  CO2 kg              0.22         1.1         6.7   if on France's grid (41 g, 2025)
  CO2 kg               2.4        12.5        74.1   if on World's grid (458 g, 2025)

Central case, roughly
  62.0 km in an average petrol car
  3,513 km by high-speed train in France (TGV)
  0.21 (1 in 5) one-way flights Paris–London, one passenger (≈350 km)
  274 kettles of 1 L boiled
  39.2 washing-machine loads at 40 °C
  1.1 showers of about 8 minutes
  ...
```

(A month of daily work on one app; your numbers will differ.)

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
| `--claude-dir` | Claude Code's folder (default `$CLAUDE_CONFIG_DIR` or `~/.claude`) |

The only network access is the Our World in Data CSV (about 170 kB), cached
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

### In CI (tests, releases, pushes)

A CI machine has none of your sessions. It can't count, but it can **check** that what is committed agrees with the ledger, without writing anything:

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
      - uses: GluonTools/footprint-ai@<a commit sha or tag>
```

The same check anywhere else: `python3 footprint_ai.py --from-ledger --update --check .` (exit 1 when out of date).

- `--from-ledger` uses the grid the ledger was estimated with, so a new year of grid data doesn't fail the check.
- `--from-ledger --update` without `--check` rewrites the badge and README from the ledger (e.g. with new coefficients). A CI job doing that and committing would need write access to the repository: prefer doing it locally.

## Security and privacy

- **What it reads:** only the `usage` numbers of each reply in `~/.claude/projects/<this repo>/`. The conversations' words are never read into the results, and a test checks they never come out.
- **What it writes in your repository:** by default, per machine, a hashed name, token totals per model, a reply count, the time of the last reply counted and a hash chain. With `--detail sessions`: session ids (random), model names, token counts and days. It never writes prompts, code, file paths or your user name. Look at `.footprint-ai/ledger.json` before you commit it the first time.
  - What it still says: how much, and (summary) when each machine last counted, or (per session) on which days you worked.
  - If even that is too much for a public repository, keep the ledger out of it (`--ledger ~/somewhere/ledger.json`, `--no-readme`).
- **Network:** one download, the public Our World in Data CSV. Nothing about you, your code or your numbers is sent anywhere; the badge is a file in your repository.
- **The hooks run this script with your user's rights.** Install it from a copy you trust, and pin the GitHub Action to a commit (`@<sha>`), not a branch. The action needs no secrets and only `contents: read`. Its one input is passed through an environment variable, not pasted into the shell.
- **One standard-library Python file:** easy to read before running, no dependencies to trust.

## Method

1. **Tokens.** Claude Code writes every session to
   `~/.claude/projects/<the project's path, with / as ->/*.jsonl` (subagents in
   subfolders). Each reply records its usage: fresh input, input written to the
   prompt cache, input read from the cache, and output. A reply spans several
   lines repeating the same usage, so replies are counted once by message id.
   These counts are exact.
2. **Energy.** `energy = Σ tokens × Wh per token (by kind) × PUE`.
   - **Wh per token is an assumption.** No provider publishes it, and it depends on
     the model, the hardware, the batch size and the context length. The ranges in
     `coefficients.json` are set so that a short chat (≈1,000 input, 500 output tokens)
     costs 0.1–1.8 Wh (≈0.55 Wh central). That brackets the published per-prompt figures:
     Google's 0.24 Wh for a median Gemini text prompt (2025) and Epoch AI's ≈0.3 Wh for a
     typical GPT-4o query (2025).
   - **The token kinds differ a lot.** Output is generated one token at a time and costs
     the most. Fresh input is processed in parallel, far cheaper per token. Cached input
     skips most of that, but the context is still read on every output step.
   - **Why cache reads matter in coding sessions.** An agent re-reads its whole context
     at each step, so cache reads are usually 95–99 % of the tokens. Their small
     per-token cost then dominates the total, and it is the least known number here.
   - **PUE** is the data centre's overhead: 1.1 / 1.15 / 1.4.
3. **CO₂.** `energy × the grid's carbon intensity`, from Our World in Data (from
   Ember and the Energy Institute), for the country and year chosen. Where the
   provider's data centres are, and what they buy (renewable contracts), is not
   public. So the default is the US grid, and `--compare` shows the spread.
   Embodied emissions (making the chips and buildings) are not included.
4. **Water.** `energy × (on-site + off-site litres per kWh)`.
   - **On-site:** cooling at the data centre, 0.1 / 0.3 / 1.0 L/kWh.
   - **Off-site:** water consumed to generate the electricity, 0.5 / 2 / 4 L/kWh.
   - These are literature ranges (e.g. Li et al., *Making AI Less "Thirsty"*, 2023), not
     Our World in Data figures.

**Low, central and high** use the low, central or high value of every assumption
at once. So the range is wide on purpose: about 30× from low to high. Read the
range, not the central figure alone.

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

The report and `SUMMARY.md` translate the numbers into things people know: km by
car or train, flights, kettles boiled, phone charges, washing-machine loads,
showers, baths. They are in `equivalents.json`, each with its value and source
(rounded, typical European figures: a sense of scale, not a measurement). Add or
change them freely: they are kept apart from `coefficients.json`, so they don't
change the estimate or its hash. Each says what it is compared with (`kg_co2`,
`kwh` or `water_l`) and how much one unit takes (`per`).

## Limits

- Only Claude Code's local session files: not claude.ai, the API used directly, or other assistants.
- Sessions deleted before they reached a ledger, or never on a machine that runs it, are not counted. With the ledger, each person's sessions are added as they run it.
- The energy per token is the weak link; the token counts are exact.

## Sources

- Google, *Measuring the environmental impact of delivering AI at Google scale* (2025): median Gemini Apps text prompt 0.24 Wh, 0.03 g CO₂e, 0.26 mL water.
- Epoch AI, *How much energy does ChatGPT use?* (2025): ≈0.3 Wh per typical GPT-4o query.
- Our World in Data, *Carbon intensity of electricity generation* (data from Ember and the Energy Institute): https://ourworldindata.org/grapher/carbon-intensity-electricity
- Comparisons: UK DESNZ/DEFRA *Greenhouse gas reporting: conversion factors* (2024), ADEME *Base Empreinte*, EU energy labels (sources per line in `equivalents.json`).
- P. Li, J. Yang, M. A. Islam, S. Ren, *Making AI Less "Thirsty": Uncovering and Addressing the Secret Water Footprint of AI Models* (2023).

## Tests

```sh
python3 -m unittest discover -s tests
```

## Licence

GNU General Public License, version 3 or (at your option) any later version: see [LICENSE](LICENSE). You may use, study, share and change it; versions you distribute must stay under the same licence.
