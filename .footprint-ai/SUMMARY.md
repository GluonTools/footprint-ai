<!-- footprint-ai tokens:5423655 -->
# AI footprint

💬 This repository was built with about **5.4 M tokens** of AI assistance (77,899 generated; the rest is context the assistant read, 5,170,629 of it from its cache).

| Estimate | low | central | high |
|---|---|---|---|
| ⚡ Energy | 0.035 kWh | **0.14 kWh** | 0.73 kWh |
| ☁️ CO₂e (United States grid, 2025, 384 g/kWh) | 0.013 kg | **0.052 kg** | 0.28 kg |
| 💧 Water | 0.045 L | **0.49 L** | 4.4 L |

The token counts are exact; the energy per token is an assumption (no provider publishes it), so read the range, not the central figure alone.

## What that compares to

| | Same as | low | central | high |
|---|---|---|---|---|
| ☁️ CO₂e | 🚗 km in an average petrol car | 0.078 (1 in 13) | **0.31 (1 in 3)** | 1.7 |
|  | 🚄 km by high-speed train in France (TGV) | 5.8 | **22.8** | 123 |
|  | ✈️ one-way flights Paris–London, one passenger (≈344 km) | 0.00026 (1 in 3,916) | **0.001 (1 in 994)** | 0.0054 (1 in 184) |
|  | 🗽 one-way flights Paris–New York, one passenger (≈5,840 km) | 1.5e-05 (1 in 64,759) | **6.1e-05 (1 in 16,432)** | 0.00033 (1 in 3,050) |
| ⚡ Energy | 🫖 kettles of 1 L boiled | 0.35 (1 in 3) | **1.4** | 7.3 |
|  | 📱 smartphone charges | 1.8 | **7.2** | 38.6 |
|  | 🧺 washing-machine cycles (their electricity) | 0.063 (1 in 16) | **0.25 (1 in 4)** | 1.3 |
|  | 🔌 km in an electric car | 0.18 (1 in 6) | **0.71** | 3.8 |
| 💧 Water | 🚿 minutes under a standard shower head | 0.0048 (1 in 210) | **0.052 (1 in 19)** | 0.46 (1 in 2) |
|  | 🧺 washing-machine cycles (their water) | 0.0013 (1 in 796) | **0.014 (1 in 73)** | 0.12 (1 in 8) |
|  | 🛁 baths | 0.00057 (1 in 1,769) | **0.0061 (1 in 163)** | 0.055 (1 in 18) |

Typical values from public sources, to give a sense of scale, not a measurement: each one's source is in [equivalents.json](https://github.com/GluonTools/footprint-ai/blob/main/equivalents.json).

## How it was counted

- Counted on 1 machine(s)
- Energy = tokens × Wh per token (by kind: output, input, cache writes, cache reads) × the data centre's PUE; CO₂e = energy × the grid's intensity; water = cooling water + the power plants' water. Every number, its source and a worked example: [footprint-ai's method](https://github.com/GluonTools/footprint-ai#method).
- Method v2, coefficients db379fa81fe6, updated 2026-12-22
- Computed by [footprint-ai](https://github.com/GluonTools/footprint-ai) from `.footprint-ai/ledger.json` (no prompts, code or paths are kept).
