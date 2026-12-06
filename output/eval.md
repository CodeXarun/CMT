# Evaluation Report

- **Mode**: OFFLINE | **Model**: `N/A (offline)` | **Samples**: 30 | **Evaluated**: 30 | **Runs**: 2

## 1. Tag Evaluation
- Precision: 0.7419 | Recall: 0.5476 | F1: 0.6301
- Exact Match: 0.4000 (12/30)

## 2. Needs-Review Evaluation
- Accuracy: 0.9000 | Precision: 1.0000 | Recall: 0.2500 | F1: 0.4000
- False Positives: 0 | False Negatives: 3
- Note: Deterministic `needs_review` checks rule eligibility and missing text, whereas staff labels in `labelled_sample.jsonl` also flag safety notes, prompt injection, and non-English text.

## 3. Incorrect Cases
- Needs-Review FP IDs: (none)
- Needs-Review FN IDs: S28, S29, S30

| Sample ID | Expected | Predicted | Incorrect | Missing |
| --- | --- | --- | --- | --- |
| S01 | repair | repair, software | software | (none) |
| S02 | 3d_printing, software | (none) | (none) | 3d_printing, software |
| S05 | software | (none) | (none) | software |
| S06 | software | electronics | electronics | software |
| S10 | 3d_printing | (none) | (none) | 3d_printing |
| S11 | electronics, woodworking | electronics | (none) | woodworking |
| S12 | electronics, metalwork | electronics, repair, textiles | repair, textiles | metalwork |
| S14 | software, textiles | (none) | (none) | software, textiles |
| S15 | 3d_printing, textiles | (none) | (none) | 3d_printing, textiles |
| S16 | 3d_printing, electronics | electronics | (none) | 3d_printing |
| S18 | 3d_printing, metalwork | metalwork | (none) | 3d_printing |
| S19 | metalwork, repair | repair, textiles | textiles | metalwork |
| S20 | software, textiles | textiles | (none) | software |
| S23 | woodworking | (none) | (none) | woodworking |
| S24 | woodworking | repair, woodworking | repair | (none) |
| S25 | textiles | woodworking | woodworking | textiles |
| S26 | metalwork | metalwork, software | software | (none) |
| S30 | electronics, repair | (none) | (none) | electronics, repair |

## 4. Run-to-Run Variation & Latency
- Variation across 2 runs: 0.00% (changed IDs: (none))
- Avg latency: 0.0001s | Median latency: 0.0000s | Total: 0.0037s
- LLM requests succeeded: 0 | Failed: 0 | Offline fallbacks: 0
