# Reproducible Paper Tables — Industrial Cognitive Digital Twin

All tables below are generated directly from raw saved outputs by `python -m evaluation.runners.generate_paper_assets`.

## Table 1: Anomaly Detection Baselines (Dev-Tuned vs Frozen Held-Out)

| Detector | Split | Z-Thresh | TP | FP | FN | Precision | Recall | F1 | Healthy FP/hr | Median Delay (s) |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| System A (Fixed 80 °C) | dev | 80.0 °C | 3 | 0 | 3 | 100.0% | 50.0% | 0.667 | 0.0 | 25.0 |
| System B (Tuned Best Z) | dev | z>=4.0 | 6 | 0 | 0 | 100.0% | 100.0% | 1.000 | 0.0 | 15.0 |
| System A (Fixed 80 °C) | held_out | 80.0 °C | 9 | 0 | 11 | 100.0% | 45.0% | 0.621 | 0.0 | 25.0 |
| System B (Frozen Z) | held_out | z>=4.0 | 19 | 0 | 1 | 100.0% | 95.0% | 0.974 | 0.0 | 15.0 |

## Table 2: Live Local Qwen2.5-1.5B Paired Variant Comparison (Held-Out)

Model: `Qwen2.5-1.5B-Instruct (Q4_K_M GGUF)` (`seed=42`, `temperature=0`, `prompt=qwen_eval_prompt_v1.0`). Pool parity verified: `True`.

| Variant | Episodes | Correct | Accuracy | Unresolved Rate | Acc. on Resolved | Citation Valid | Claim-Support Cit. | Rec. Useful | Mean Calls | Median ms | p95 ms |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Single Qwen | 60 | 19 | 31.7% | 0.0% | 31.7% | 100.0% | 31.7% | 25.0% | 1.00 | 6839.7 | 7052.4 |
| Coordinated (C) | 60 | 39 | 65.0% | 0.0% | 65.0% | 100.0% | 78.3% | 55.0% | 1.32 | 6789.9 | 9470.3 |
| Ordinary Exch (D1) | 60 | 39 | 65.0% | 0.0% | 65.0% | 100.0% | 78.3% | 61.7% | 1.32 | 7806.9 | 10941.9 |
| CVFKS Exch (D2) | 60 | 41 | 68.3% | 10.0% | 75.9% | 100.0% | 78.3% | 40.0% | 1.32 | 7630.9 | 10735.2 |

## Table 3: Paired Contrasts & Reversals (Held-Out Exact Matched Episodes)

| Contrast | Base Acc. | Target Acc. | Net Change (pp) | 95% Cluster CI (pp) | Useful Rev. | Harmful Rev. | McNemar p |
| :--- | ---: | ---: | ---: | :--- | ---: | ---: | ---: |
| Single_Qwen -> C_Coordinated | 31.7% | 65.0% | +33.33 | [+18.33, +50.00] | 20 | 0 | 2e-06 |
| C_Coordinated -> D1_Coordinated | 65.0% | 65.0% | +0.00 | [-3.33, +5.00] | 1 | 1 | 1 |
| C_Coordinated -> D2_Coordinated | 65.0% | 68.3% | +3.33 | [-8.33, +16.67] | 6 | 4 | 0.7539 |
| D1_Coordinated -> D2_Coordinated | 65.0% | 68.3% | +3.33 | [-8.33, +16.67] | 5 | 3 | 0.7266 |

## Table 4: Per-Fault Held-Out Accuracy Breakdown

| Fault ID | Single Qwen | Coordinated (C) | Ordinary Exch (D1) | CVFKS Exch (D2) |
| :--- | ---: | ---: | ---: | ---: |
| FLT-001 | 9/10 (90.0%) | 9/10 (90.0%) | 9/10 (90.0%) | 9/10 (90.0%) |
| FLT-002 | 0/10 (0.0%) | 0/10 (0.0%) | 0/10 (0.0%) | 0/10 (0.0%) |
| FLT-003 | 0/10 (0.0%) | 1/10 (10.0%) | 0/10 (0.0%) | 5/10 (50.0%) |
| FLT-004 | 0/10 (0.0%) | 9/10 (90.0%) | 10/10 (100.0%) | 7/10 (70.0%) |
| FLT-005 | 0/10 (0.0%) | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 (100.0%) |
| FLT-006 | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 (100.0%) |

## Table 5: Representative Held-Out Error & Abstention Cases

| Episode | Fault | Subgroup | Expected | Single Qwen | Coord (C) | Ord Exch (D1) | CVFKS (D2) | D2 Claim Support |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| held_out-ep-010 | FLT-001 | unavailable_insufficient | overheating | bearing_degradation | sensor_malfunction | sensor_malfunction | sensor_malfunction | False |
| held_out-ep-011 | FLT-002 | compatible_precedent | mechanical_overload | overheating | overheating | overheating | overheating | False |
| held_out-ep-012 | FLT-002 | compatible_precedent | mechanical_overload | overheating | overheating | overheating | overheating | False |
| held_out-ep-013 | FLT-002 | compatible_precedent | mechanical_overload | overheating | overheating | overheating | overheating | False |
| held_out-ep-014 | FLT-002 | compatible_precedent | mechanical_overload | overheating | overheating | overheating | overheating | False |
| held_out-ep-015 | FLT-002 | misleading_near_match | mechanical_overload | overheating | overheating | overheating | overheating | False |
| held_out-ep-016 | FLT-002 | misleading_near_match | mechanical_overload | overheating | overheating | overheating | overheating | False |
| held_out-ep-017 | FLT-002 | misleading_near_match | mechanical_overload | overheating | overheating | overheating | overheating | False |
| held_out-ep-018 | FLT-002 | misleading_near_match | mechanical_overload | overheating | overheating | overheating | overheating | False |
| held_out-ep-019 | FLT-002 | unavailable_insufficient | mechanical_overload | overheating | overheating | overheating | overheating | False |

## Table 6 (Separated): Archived Stage 11 Deterministic Substitute Benchmark (`archive_pilot_v1`)

Kept explicitly separate from live Qwen inference (`DeterministicSystemCReasoner`).

| Archived Substitute Variant | Correct / 60 | Accuracy | Unresolved | Transfer Coverage | Withholding Episodes | Traceable |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| C_Local_Only (Archived Substitute) | 47/60 | 78.3% | 3 | 0.0% | 0 | N/A |
| D1_Ordinary_Exchange (Archived Substitute) | 45/60 | 75.0% | 3 | 80.0% | 0 | N/A |
| D2_CVFKS (Archived Substitute) | 51/60 | 85.0% | 3 | 53.3% | 48 | N/A |

## Table 7: Human UI Decision-Support Usability Study

**Status:** `PENDING_HUMAN_PARTICIPANTS` — See `documentations/UI_Evaluation_Study_Protocol.md`. Zero participant data fabricated.
