<!-- footprint-ai tokens:10671080 -->
# AI footprint

💬 This repository was built with about **10.7 M tokens** of AI assistance (108,640 generated; the rest is context the assistant read, 10,323,920 of it from its cache).

| Estimate | low | central | high |
|---|---|---|---|
| ⚡ Energy | 0.051 kWh | **0.21 kWh** | 1.2 kWh |
| ☁️ CO₂e (United States grid, 2025, 384 g/kWh) | 0.02 kg | **0.079 kg** | 0.45 kg |
| 💧 Water | 0.067 L | **0.75 L** | 7 L |

The token counts are exact; the energy per token is an assumption (no provider publishes it), so read the range, not the central figure alone.

## What that compares to

| | Same as | low | central | high |
|---|---|---|---|---|
| ☁️ CO₂e | 🚗 km in an average petrol car | 0.12 (1 in 9) | **0.47 (1 in 2)** | 2.6 |
|  | 🚄 km by high-speed train in France (TGV) | 8.6 | **34.5** | 194 |
|  | ✈️ one-way flights Paris–London, one passenger (≈344 km) | 0.00038 (1 in 2,643) | **0.0015 (1 in 655)** | 0.0086 (1 in 116) |
|  | 🗽 one-way flights Paris–New York, one passenger (≈5,840 km) | 2.3e-05 (1 in 43,710) | **9.2e-05 (1 in 10,838)** | 0.00052 (1 in 1,924) |
| ⚡ Energy | 🫖 kettles of 1 L boiled | 0.51 (1 in 2) | **2.1** | 11.6 |
|  | 📱 smartphone charges | 2.7 | **10.9** | 61.2 |
|  | 🧺 washing-machine cycles (their electricity) | 0.093 (1 in 11) | **0.38 (1 in 3)** | 2.1 |
|  | 🔌 km in an electric car | 0.27 (1 in 4) | **1.1** | 6.1 |
| 💧 Water | 🚿 minutes under a standard shower head | 0.0071 (1 in 142) | **0.078 (1 in 13)** | 0.74 |
|  | 🧺 washing-machine cycles (their water) | 0.0019 (1 in 537) | **0.021 (1 in 48)** | 0.19 (1 in 5) |
|  | 🛁 baths | 0.00084 (1 in 1,194) | **0.0093 (1 in 107)** | 0.087 (1 in 11) |

Typical values from public sources, to give a sense of scale, not a measurement: each one's source is in [equivalents.json](https://github.com/GluonTools/footprint-ai/blob/main/equivalents.json).

## How it was counted

- Counted on 1 machine(s)
- Energy = tokens × Wh per token (by kind: output, input, cache writes, cache reads) × the data centre's PUE; CO₂e = energy × the grid's intensity; water = cooling water + the power plants' water. Every number, its source and a worked example: [footprint-ai's method](https://github.com/GluonTools/footprint-ai#method).
- Method v2, coefficients db379fa81fe6, updated 2026-12-23
- Computed by [footprint-ai](https://github.com/GluonTools/footprint-ai) from `.footprint-ai/ledger.json` (no prompts, code or paths are kept).
