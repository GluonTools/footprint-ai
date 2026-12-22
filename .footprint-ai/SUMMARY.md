<!-- footprint-ai tokens:8637429 -->
# AI footprint

💬 This repository was built with about **8.6 M tokens** of AI assistance (103,565 generated; the rest is context the assistant read, 8,305,275 of it from its cache).

| Estimate | low | central | high |
|---|---|---|---|
| ⚡ Energy | 0.047 kWh | **0.19 kWh** | 1 kWh |
| ☁️ CO₂e (United States grid, 2025, 384 g/kWh) | 0.018 kg | **0.072 kg** | 0.4 kg |
| 💧 Water | 0.062 L | **0.68 L** | 6.2 L |

The token counts are exact; the energy per token is an assumption (no provider publishes it), so read the range, not the central figure alone.

## What that compares to

| | Same as | low | central | high |
|---|---|---|---|---|
| ☁️ CO₂e | 🚗 km in an average petrol car | 0.11 (1 in 9) | **0.43 (1 in 2)** | 2.3 |
|  | 🚄 km by high-speed train in France (TGV) | 7.9 | **31.4** | 174 |
|  | ✈️ one-way flights Paris–London, one passenger (≈344 km) | 0.00035 (1 in 2,866) | **0.0014 (1 in 719)** | 0.0077 (1 in 130) |
|  | 🗽 one-way flights Paris–New York, one passenger (≈5,840 km) | 2.1e-05 (1 in 47,399) | **8.4e-05 (1 in 11,891)** | 0.00046 (1 in 2,155) |
| ⚡ Energy | 🫖 kettles of 1 L boiled | 0.47 (1 in 2) | **1.9** | 10.4 |
|  | 📱 smartphone charges | 2.5 | **9.9** | 54.6 |
|  | 🧺 washing-machine cycles (their electricity) | 0.086 (1 in 12) | **0.34 (1 in 3)** | 1.9 |
|  | 🔌 km in an electric car | 0.25 (1 in 4) | **0.99** | 5.4 |
| 💧 Water | 🚿 minutes under a standard shower head | 0.0065 (1 in 154) | **0.071 (1 in 14)** | 0.66 (1 in 2) |
|  | 🧺 washing-machine cycles (their water) | 0.0017 (1 in 583) | **0.019 (1 in 53)** | 0.17 (1 in 6) |
|  | 🛁 baths | 0.00077 (1 in 1,295) | **0.0085 (1 in 118)** | 0.078 (1 in 13) |

Typical values from public sources, to give a sense of scale, not a measurement: each one's source is in [equivalents.json](https://github.com/GluonTools/footprint-ai/blob/main/equivalents.json).

## How it was counted

- Counted on 1 machine(s)
- Energy = tokens × Wh per token (by kind: output, input, cache writes, cache reads) × the data centre's PUE; CO₂e = energy × the grid's intensity; water = cooling water + the power plants' water. Every number, its source and a worked example: [footprint-ai's method](https://github.com/GluonTools/footprint-ai#method).
- Method v2, coefficients db379fa81fe6, updated 2026-12-22
- Computed by [footprint-ai](https://github.com/GluonTools/footprint-ai) from `.footprint-ai/ledger.json` (no prompts, code or paths are kept).
