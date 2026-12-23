<!-- footprint-ai tokens:9897579 -->
# AI footprint

💬 This repository was built with about **9.9 M tokens** of AI assistance (106,994 generated; the rest is context the assistant read, 9,554,959 of it from its cache).

| Estimate | low | central | high |
|---|---|---|---|
| ⚡ Energy | 0.05 kWh | **0.2 kWh** | 1.1 kWh |
| ☁️ CO₂e (United States grid, 2025, 384 g/kWh) | 0.019 kg | **0.077 kg** | 0.43 kg |
| 💧 Water | 0.065 L | **0.72 L** | 6.7 L |

The token counts are exact; the energy per token is an assumption (no provider publishes it), so read the range, not the central figure alone.

## What that compares to

| | Same as | low | central | high |
|---|---|---|---|---|
| ☁️ CO₂e | 🚗 km in an average petrol car | 0.11 (1 in 9) | **0.45 (1 in 2)** | 2.5 |
|  | 🚄 km by high-speed train in France (TGV) | 8.3 | **33.4** | 187 |
|  | ✈️ one-way flights Paris–London, one passenger (≈344 km) | 0.00037 (1 in 2,717) | **0.0015 (1 in 677)** | 0.0083 (1 in 121) |
|  | 🗽 one-way flights Paris–New York, one passenger (≈5,840 km) | 2.2e-05 (1 in 44,934) | **8.9e-05 (1 in 11,191)** | 0.0005 (1 in 2,003) |
| ⚡ Energy | 🫖 kettles of 1 L boiled | 0.5 (1 in 2) | **2.0** | 11.2 |
|  | 📱 smartphone charges | 2.6 | **10.5** | 58.8 |
|  | 🧺 washing-machine cycles (their electricity) | 0.091 (1 in 11) | **0.36 (1 in 3)** | 2.0 |
|  | 🔌 km in an electric car | 0.26 (1 in 4) | **1.0** | 5.8 |
| 💧 Water | 🚿 minutes under a standard shower head | 0.0069 (1 in 146) | **0.076 (1 in 13)** | 0.71 |
|  | 🧺 washing-machine cycles (their water) | 0.0018 (1 in 552) | **0.02 (1 in 50)** | 0.19 (1 in 5) |
|  | 🛁 baths | 0.00081 (1 in 1,227) | **0.009 (1 in 111)** | 0.084 (1 in 12) |

Typical values from public sources, to give a sense of scale, not a measurement: each one's source is in [equivalents.json](https://github.com/GluonTools/footprint-ai/blob/main/equivalents.json).

## How it was counted

- Counted on 1 machine(s)
- Energy = tokens × Wh per token (by kind: output, input, cache writes, cache reads) × the data centre's PUE; CO₂e = energy × the grid's intensity; water = cooling water + the power plants' water. Every number, its source and a worked example: [footprint-ai's method](https://github.com/GluonTools/footprint-ai#method).
- Method v2, coefficients db379fa81fe6, updated 2026-12-23
- Computed by [footprint-ai](https://github.com/GluonTools/footprint-ai) from `.footprint-ai/ledger.json` (no prompts, code or paths are kept).
