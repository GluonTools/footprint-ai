<!-- footprint-ai tokens:9137502 -->
# AI footprint

💬 This repository was built with about **9.1 M tokens** of AI assistance (105,014 generated; the rest is context the assistant read, 8,802,545 of it from its cache).

| Estimate | low | central | high |
|---|---|---|---|
| ⚡ Energy | 0.048 kWh | **0.19 kWh** | 1.1 kWh |
| ☁️ CO₂e (United States grid, 2025, 384 g/kWh) | 0.019 kg | **0.074 kg** | 0.41 kg |
| 💧 Water | 0.063 L | **0.69 L** | 6.4 L |

The token counts are exact; the energy per token is an assumption (no provider publishes it), so read the range, not the central figure alone.

## What that compares to

| | Same as | low | central | high |
|---|---|---|---|---|
| ☁️ CO₂e | 🚗 km in an average petrol car | 0.11 (1 in 9) | **0.44 (1 in 2)** | 2.4 |
|  | 🚄 km by high-speed train in France (TGV) | 8.0 | **32.2** | 179 |
|  | ✈️ one-way flights Paris–London, one passenger (≈344 km) | 0.00036 (1 in 2,809) | **0.0014 (1 in 703)** | 0.0079 (1 in 127) |
|  | 🗽 one-way flights Paris–New York, one passenger (≈5,840 km) | 2.2e-05 (1 in 46,463) | **8.6e-05 (1 in 11,624)** | 0.00048 (1 in 2,093) |
| ⚡ Energy | 🫖 kettles of 1 L boiled | 0.48 (1 in 2) | **1.9** | 10.7 |
|  | 📱 smartphone charges | 2.5 | **10.1** | 56.3 |
|  | 🧺 washing-machine cycles (their electricity) | 0.088 (1 in 11) | **0.35 (1 in 3)** | 1.9 |
|  | 🔌 km in an electric car | 0.25 (1 in 4) | **1.0** | 5.6 |
| 💧 Water | 🚿 minutes under a standard shower head | 0.0066 (1 in 151) | **0.073 (1 in 14)** | 0.68 |
|  | 🧺 washing-machine cycles (their water) | 0.0018 (1 in 571) | **0.019 (1 in 52)** | 0.18 (1 in 6) |
|  | 🛁 baths | 0.00079 (1 in 1,269) | **0.0087 (1 in 115)** | 0.08 (1 in 12) |

Typical values from public sources, to give a sense of scale, not a measurement: each one's source is in [equivalents.json](https://github.com/GluonTools/footprint-ai/blob/main/equivalents.json).

## How it was counted

- Counted on 1 machine(s)
- Energy = tokens × Wh per token (by kind: output, input, cache writes, cache reads) × the data centre's PUE; CO₂e = energy × the grid's intensity; water = cooling water + the power plants' water. Every number, its source and a worked example: [footprint-ai's method](https://github.com/GluonTools/footprint-ai#method).
- Method v2, coefficients db379fa81fe6, updated 2026-12-22
- Computed by [footprint-ai](https://github.com/GluonTools/footprint-ai) from `.footprint-ai/ledger.json` (no prompts, code or paths are kept).
