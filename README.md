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
  69.7 km in an average petrol car
  272 kettles of 1 L boiled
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
| `--claude-dir` | Claude Code's folder (default `$CLAUDE_CONFIG_DIR` or `~/.claude`) |

The only network access is the Our World in Data CSV (about 170 kB), cached
for 30 days in `~/.cache/footprint-ai/`. Nothing about you or your code is sent.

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

## Limits

- Only Claude Code's local session files: not claude.ai, the API used directly, or other assistants.
- Sessions you deleted, or that were never on this machine, are not counted.
- The energy per token is the weak link; the token counts are exact.

## Sources

- Google, *Measuring the environmental impact of delivering AI at Google scale* (2025): median Gemini Apps text prompt 0.24 Wh, 0.03 g CO₂e, 0.26 mL water.
- Epoch AI, *How much energy does ChatGPT use?* (2025): ≈0.3 Wh per typical GPT-4o query.
- Our World in Data, *Carbon intensity of electricity generation* (data from Ember and the Energy Institute): https://ourworldindata.org/grapher/carbon-intensity-electricity
- P. Li, J. Yang, M. A. Islam, S. Ren, *Making AI Less "Thirsty": Uncovering and Addressing the Secret Water Footprint of AI Models* (2023).

## Tests

```sh
python3 -m unittest discover -s tests
```

## Licence

MIT
