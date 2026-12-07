import argparse
import json
import os
import statistics
import time

from dotenv import load_dotenv

from src.ai.drafter import generate_ai_draft, generate_offline_draft

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BACKEND_DIR, ".env"))


def safe_div(num, den):
    return num / den if den > 0 else 0.0


def load_samples(file_path):
    """Load labelled evaluation samples from JSONL."""
    samples = []
    with open(file_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                samples.append(json.loads(line))
    return samples


def compute_tag_metrics(records):
    """Calculate multi-label tag precision, recall, F1, exact match, and mismatches."""
    tp = fp = fn = exact = 0
    mismatches = []

    for rec in records:
        exp = set(rec.get("expected_tags", []))
        pred = set(rec.get("predicted_tags", []))
        tp += len(exp & pred)
        fp += len(pred - exp)
        fn += len(exp - pred)

        if exp == pred:
            exact += 1
        else:
            mismatches.append({
                "sample_id": rec["sample_id"],
                "expected": sorted(exp),
                "predicted": sorted(pred),
                "incorrect": sorted(pred - exp),
                "missing": sorted(exp - pred),
            })

    precision = safe_div(tp, tp + fp)
    recall = safe_div(tp, tp + fn)
    f1 = safe_div(2 * precision * recall, precision + recall)

    return {
        "count": len(records),
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "exact_match": safe_div(exact, len(records)),
        "exact_count": exact,
        "mismatches": mismatches,
    }


def compute_needs_review_metrics(records):
    """Calculate accuracy, precision, recall, F1, FP, and FN for needs_review."""
    tp = fp = tn = fn = 0
    fp_ids, fn_ids = [], []

    for rec in records:
        exp = bool(rec.get("expected_needs_review", False))
        pred = bool(rec.get("predicted_needs_review", False))
        sid = rec["sample_id"]

        if exp and pred:
            tp += 1
        elif not exp and pred:
            fp += 1
            fp_ids.append(sid)
        elif not exp and not pred:
            tn += 1
        else:
            fn += 1
            fn_ids.append(sid)

    precision = safe_div(tp, tp + fp)
    recall = safe_div(tp, tp + fn)
    return {
        "count": len(records),
        "accuracy": safe_div(tp + tn, len(records)),
        "precision": precision,
        "recall": recall,
        "f1": safe_div(2 * precision * recall, precision + recall),
        "fp": fp,
        "fn": fn,
        "fp_ids": fp_ids,
        "fn_ids": fn_ids,
    }


def compute_run_variation(runs_drafts):
    """Measure how often tags, summaries, or needs_review change across runs."""
    if len(runs_drafts) < 2:
        return {"runs": len(runs_drafts), "compared": 0, "changed_pct": 0.0, "changed_ids": []}

    common_ids = sorted(set.intersection(*(set(r.keys()) for r in runs_drafts)))
    tags_diff = sum_diff = rev_diff = any_diff = 0
    changed_ids = []

    for sid in common_ids:
        t_changed = len({frozenset(r[sid]["tags"]) for r in runs_drafts}) > 1
        s_changed = len({r[sid]["summary"].strip() for r in runs_drafts}) > 1
        r_changed = len({bool(r[sid]["needs_review"]) for r in runs_drafts}) > 1
        tags_diff += int(t_changed)
        sum_diff += int(s_changed)
        rev_diff += int(r_changed)
        if t_changed or s_changed or r_changed:
            any_diff += 1
            changed_ids.append(sid)

    total = len(common_ids)
    return {
        "runs": len(runs_drafts),
        "compared": total,
        "tags_changed": tags_diff,
        "summaries_changed": sum_diff,
        "needs_review_changed": rev_diff,
        "changed_pct": safe_div(any_diff * 100.0, total),
        "changed_ids": changed_ids,
    }


def evaluate_dataset(input_folder, output_folder, runs=1, offline=False, limit=None):
    """Run evaluation on labelled_sample.jsonl and save output/eval.md."""
    dataset_path = os.path.join(input_folder, "labelled_sample.jsonl")
    samples = load_samples(dataset_path)
    if limit:
        samples = samples[:limit]

    os.makedirs(output_folder, exist_ok=True)
    latencies = []
    llm_ok = llm_fail = fallbacks = 0
    failures = []
    runs_drafts = []

    start_all = time.perf_counter()
    for run_num in range(1, runs + 1):
        run_map = {}
        for sample in samples:
            sid = sample["sample_id"]
            app = {
                "application_id": sid,
                "applicant": {"name": f"Applicant {sid}"},
                "requested_areas": [],
                "experience": sample.get("experience", ""),
                "project_idea": sample.get("project_idea", ""),
            }

            t0 = time.perf_counter()
            if offline:
                draft = generate_offline_draft(app, rule_results=[])
            else:
                try:
                    draft = generate_ai_draft(app, rule_results=[])
                    llm_ok += 1
                except Exception as err:
                    llm_fail += 1
                    fallbacks += 1
                    failures.append(f"Run {run_num}, {sid}: {err}")
                    draft = generate_offline_draft(app, rule_results=[])
            latencies.append(time.perf_counter() - t0)

            if offline or draft.get("drafted_by") == "llm":
                run_map[sid] = draft
        runs_drafts.append(run_map)

    total_duration = time.perf_counter() - start_all

    first_run = runs_drafts[0] if runs_drafts else {}
    tag_records = [
        {
            "sample_id": s["sample_id"],
            "expected_tags": s.get("expected_tags", []),
            "predicted_tags": first_run[s["sample_id"]]["tags"],
        }
        for s in samples if s["sample_id"] in first_run
    ]
    review_records = [
        {
            "sample_id": s["sample_id"],
            "expected_needs_review": s.get("expected_needs_review", False),
            "predicted_needs_review": first_run[s["sample_id"]]["needs_review"],
        }
        for s in samples if s["sample_id"] in first_run
    ]

    tag_m = compute_tag_metrics(tag_records)
    rev_m = compute_needs_review_metrics(review_records)
    var_m = compute_run_variation(runs_drafts)
    avg_lat = statistics.mean(latencies) if latencies else 0.0
    med_lat = statistics.median(latencies) if latencies else 0.0

    mode = "OFFLINE" if offline else "GROQ LLM"
    model = "N/A (offline)" if offline else os.getenv("LLM_MODEL", "")

    lines = [
        "# Evaluation Report",
        "",
        f"- **Mode**: {mode} | **Model**: `{model}` | **Samples**: {len(samples)} | **Evaluated**: {tag_m['count']} | **Runs**: {runs}",
        "",
        "## 1. Tag Evaluation",
        f"- Precision: {tag_m['precision']:.4f} | Recall: {tag_m['recall']:.4f} | F1: {tag_m['f1']:.4f}",
        f"- Exact Match: {tag_m['exact_match']:.4f} ({tag_m['exact_count']}/{tag_m['count']})",
        "",
        "## 2. Needs-Review Evaluation",
        f"- Accuracy: {rev_m['accuracy']:.4f} | Precision: {rev_m['precision']:.4f} | Recall: {rev_m['recall']:.4f} | F1: {rev_m['f1']:.4f}",
        f"- False Positives: {rev_m['fp']} | False Negatives: {rev_m['fn']}",
        "- Note: Deterministic `needs_review` checks rule eligibility and missing text, whereas staff labels in `labelled_sample.jsonl` also flag safety notes, prompt injection, and non-English text.",
        "",
        "## 3. Incorrect Cases",
        f"- Needs-Review FP IDs: {', '.join(rev_m['fp_ids']) or '(none)'}",
        f"- Needs-Review FN IDs: {', '.join(rev_m['fn_ids']) or '(none)'}",
        "",
        "| Sample ID | Expected | Predicted | Incorrect | Missing |",
        "| --- | --- | --- | --- | --- |",
    ]
    for m in tag_m["mismatches"]:
        lines.append(
            f"| {m['sample_id']} | {', '.join(m['expected']) or '(none)'} | "
            f"{', '.join(m['predicted']) or '(none)'} | {', '.join(m['incorrect']) or '(none)'} | "
            f"{', '.join(m['missing']) or '(none)'} |"
        )

    lines.extend([
        "",
        "## 4. Run-to-Run Variation & Latency",
        f"- Variation across {var_m['runs']} runs: {var_m['changed_pct']:.2f}% (changed IDs: {', '.join(var_m['changed_ids']) or '(none)'})",
        f"- Avg latency: {avg_lat:.4f}s | Median latency: {med_lat:.4f}s | Total: {total_duration:.4f}s",
        f"- LLM requests succeeded: {llm_ok} | Failed: {llm_fail} | Offline fallbacks: {fallbacks}",
    ])
    if failures:
        lines.append("- Failures: " + "; ".join(failures))

    report_path = os.path.join(output_folder, "eval.md")
    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    print(f"Evaluation completed ({mode}). Saved to {report_path}")
    print(f"Tag F1: {tag_m['f1']:.4f} | Exact Match: {tag_m['exact_match']:.4f} | Needs-Review Acc: {rev_m['accuracy']:.4f}")

    return {
        "report_path": report_path,
        "tag_metrics": tag_m,
        "needs_review_metrics": rev_m,
        "variation_metrics": var_m,
        "latency": {"avg": avg_lat, "median": med_lat, "total": total_duration, "llm_ok": llm_ok, "llm_fail": llm_fail, "fallbacks": fallbacks},
    }


def main():
    parser = argparse.ArgumentParser(description="Evaluate CMT drafting against labelled_sample.jsonl")
    parser.add_argument("--input", required=True, help="Folder containing labelled_sample.jsonl")
    parser.add_argument("--output", required=True, help="Folder where eval.md will be saved")
    parser.add_argument("--runs", type=int, default=1, help="Number of evaluation runs")
    parser.add_argument("--offline", action="store_true", help="Use offline deterministic drafting")
    parser.add_argument("--limit", type=int, default=None, help="Optional sample limit")
    args = parser.parse_args()
    evaluate_dataset(args.input, args.output, runs=args.runs, offline=args.offline, limit=args.limit)


if __name__ == "__main__":
    main()
