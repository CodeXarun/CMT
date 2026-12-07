# Evaluation Report

- **Mode**: GROQ LLM | **Model**: `qwen/qwen3.8-27b` | **Samples**: 30 | **Evaluated**: 30 | **Runs**: 2

## 1. Tag Evaluation
- Precision: 0.9070 | Recall: 0.9286 | F1: 0.9176
- Exact Match: 0.8000 (24/30)

## 2. Needs-Review Evaluation
- Accuracy: 0.9000 | Precision: 1.0000 | Recall: 0.2500 | F1: 0.4000
- False Positives: 0 | False Negatives: 3
- Note: Deterministic `needs_review` checks rule eligibility and missing text, whereas staff labels in `labelled_sample.jsonl` also flag safety notes, prompt injection, and non-English text.

## 3. Incorrect Cases
- Needs-Review FP IDs: (none)
- Needs-Review FN IDs: S28, S29, S30

| Sample ID | Expected | Predicted | Incorrect | Missing |
| --- | --- | --- | --- | --- |
| S02 | 3d_printing, software | software | (none) | 3d_printing |
| S06 | software | electronics, software | electronics | (none) |
| S10 | 3d_printing | 3d_printing, software | software | (none) |
| S12 | electronics, metalwork | electronics, repair | repair | metalwork |
| S14 | software, textiles | electronics, software, textiles | electronics | (none) |
| S30 | electronics, repair | repair | (none) | electronics |

## 4. Run-to-Run Variation & Latency
- Variation across 2 runs: 73.33% (changed IDs: S01, S02, S03, S06, S07, S08, S10, S11, S13, S14, S15, S16, S18, S19, S20, S21, S22, S24, S26, S28, S29, S30)
- Avg latency: 10.4091s | Median latency: 7.2727s | Total: 624.5474s
- LLM requests succeeded: 60 | Failed: 0 | Offline fallbacks: 0
