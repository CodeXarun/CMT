import os
import json
import csv
import time
import sys

from src.pipeline.reader import read_applications
from src.pipeline.validator import validate_application
from src.pipeline.deduplicator import deduplicate_applications
from src.rules.rule_engine import check_application_rules
from src.ai.drafter import generate_offline_draft, generate_ai_draft

LIVE_DRAFTS_FILE = "drafts.jsonl"
LIVE_ARCHIVE_FILE = "drafts_live.jsonl"
OFFLINE_DRAFTS_FILE = "drafts_offline.jsonl"

DEFAULT_REQUEST_DELAY = 12.0


def save_csv(file_path, columns, rows):
    with open(file_path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def save_jsonl(file_path, records):
    """Write JSONL atomically using a temporary file and os.replace."""
    parent = os.path.dirname(os.path.abspath(file_path))
    os.makedirs(parent, exist_ok=True)
    tmp_path = f"{file_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")
        file.flush()
        os.fsync(file.fileno())
    os.replace(tmp_path, file_path)


def count_llm_drafts(file_path):
    """Count genuine LLM drafts already stored in a JSONL file."""
    if not os.path.exists(file_path):
        return 0

    count = 0
    with open(file_path, "r", encoding="utf-8") as file:
        for raw_line in file:
            line = raw_line.strip()
            if not line:
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict) and record.get("drafted_by") == "llm":
                count += 1
    return count


def load_reusable_llm_drafts(file_path, configured_model, valid_ids):
    """Load existing valid LLM drafts matching configured_model and valid_ids."""
    reusable = {}
    if not configured_model or not os.path.exists(file_path):
        return reusable

    with open(file_path, "r", encoding="utf-8") as file:
        for raw_line in file:
            line = raw_line.strip()
            if not line:
                continue
            try:
                draft = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(draft, dict):
                continue
            app_id = draft.get("application_id")
            if (
                app_id in valid_ids
                and app_id not in reusable
                and draft.get("drafted_by") == "llm"
                and draft.get("model") == configured_model
            ):
                reusable[app_id] = draft
    return reusable


def _progress_glyphs():
    """Pick progress-bar characters the current stdout can actually encode."""
    encoding = getattr(sys.stdout, "encoding", None)
    if encoding:
        try:
            "\u2588\u2591".encode(encoding)
            return "\u2588", "\u2591"
        except (LookupError, UnicodeEncodeError):
            pass
    return "#", "-"


def _progress_line(bar, percentage, completed, total, success, failed, fallback, elapsed):
    return (
        f"\rProgress: [{bar}] {percentage:5.1f}% "
        f"| {completed}/{total} "
        f"| LLM Success: {success} "
        f"| Failed: {failed} "
        f"| Fallback: {fallback} "
        f"| Time: {elapsed:.1f}s"
    )


def display_progress(completed, total, success, failed, fallback, start_time):
    if total == 0:
        return

    percentage = completed / total * 100
    bar_length = 30
    filled = int(bar_length * completed / total)

    full, empty = _progress_glyphs()
    bar = full * filled + empty * (bar_length - filled)
    elapsed = time.perf_counter() - start_time
    line = _progress_line(bar, percentage, completed, total, success, failed, fallback, elapsed)

    try:
        sys.stdout.write(line)
    except UnicodeEncodeError:
        # cp1252 consoles and redirected output cannot encode the block glyphs.
        ascii_bar = "#" * filled + "-" * (bar_length - filled)
        sys.stdout.write(
            _progress_line(
                ascii_bar, percentage, completed, total, success, failed, fallback, elapsed
            )
        )
    sys.stdout.flush()


def _make_stdout_safe():
    """Prevent UnicodeEncodeError from aborting a long run (e.g. redirected PowerShell output)."""
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if not callable(reconfigure):
        return
    try:
        reconfigure(errors="replace")
    except (ValueError, OSError):
        pass


def process_applications(
    input_folder,
    output_folder,
    offline=False,
    request_delay=None,
    require_llm=False,
    resume=False,
    limit=None,
):
    if offline and require_llm:
        raise ValueError("Cannot use --offline and --require-llm together.")

    _make_stdout_safe()
    pipeline_start = time.perf_counter()

    if request_delay is None:
        try:
            request_delay = float(os.getenv("LLM_REQUEST_DELAY", str(DEFAULT_REQUEST_DELAY)))
        except ValueError:
            request_delay = DEFAULT_REQUEST_DELAY

    os.makedirs(output_folder, exist_ok=True)

    # Step 1: Read applications
    print("\n[1/9] Reading applications...", flush=True)

    file_path = os.path.join(input_folder, "applications.jsonl")
    applications, read_errors = read_applications(file_path)

    rejected = []

    for error in read_errors:
        rejected.append({
            "line_number": error["line_number"],
            "application_id": "",
            "reason": error["reason"]
        })

    # Step 2: Validate applications
    print("[2/9] Validating applications...", flush=True)

    valid_applications = []

    for record in applications:
        is_valid, errors = validate_application(record["data"])

        if is_valid:
            valid_applications.append(record)
        else:
            rejected.append({
                "line_number": record["line_number"],
                "application_id": record["data"].get("application_id", ""),
                "reason": "; ".join(errors)
            })

    # Step 3: Remove duplicates
    print("[3/9] Removing duplicate applications...", flush=True)

    current_applications, superseded = deduplicate_applications(
        valid_applications
    )

    if limit:
        current_applications = current_applications[:limit]
        print(f"Limited run: processing only the first {len(current_applications)} applications.", flush=True)

    # Step 4: Load area rules
    print("[4/9] Loading area rules...", flush=True)

    areas_file = os.path.join(input_folder, "areas.json")

    with open(areas_file, "r", encoding="utf-8") as file:
        areas_data = json.load(file)

    # Step 5: Check application rules
    print("[5/9] Running business rules...", flush=True)

    rule_checks = []
    rule_results_by_application = {}

    for record in current_applications:
        application = record["data"]

        results = check_application_rules(application, areas_data)

        rule_results_by_application[
            application["application_id"]
        ] = results

        # One row per (area, check): application_id, area_id, check, result, detail.
        for result in results:
            rule_checks.extend(result["rows"])

    # Step 6: Generate drafts
    drafts_path = os.path.join(output_folder, LIVE_DRAFTS_FILE)
    offline_drafts_path = os.path.join(output_folder, OFFLINE_DRAFTS_FILE)
    live_archive_path = os.path.join(output_folder, LIVE_ARCHIVE_FILE)
    configured_model = os.getenv("LLM_MODEL", "").strip()
    ordered_ids = [r["data"]["application_id"] for r in current_applications]
    valid_id_set = set(ordered_ids)

    # Existing genuine LLM drafts are never overwritten by an offline run.
    protected_live_drafts = count_llm_drafts(drafts_path)

    reusable_drafts = (
        load_reusable_llm_drafts(drafts_path, configured_model, valid_id_set)
        if (resume and not offline)
        else {}
    )
    drafts_by_id = dict(reusable_drafts)

    live_groq_drafts = 0
    reused_llm_drafts = 0
    offline_fallback_drafts = 0
    failed_applications = 0

    total_apps = len(current_applications)
    draft_start = time.perf_counter()

    print("\n[6/9] GENERATING APPLICATION DRAFTS", flush=True)
    mode_label = (
        "OFFLINE"
        if offline
        else ("STRICT GROQ LLM (no fallback)" if require_llm else "LIVE GROQ LLM")
    )
    print("Mode:", mode_label, flush=True)
    if resume and not offline:
        print(f"Resume enabled: {len(reusable_drafts)} matching LLM drafts loaded", flush=True)
    print(f"Total applications: {total_apps}", flush=True)

    if not offline:
        from src.ai import llm_client

        print(
            "Request pacing: floor {:.1f}s, token budget {:.0f} OTPM, output estimate {:.0f} tokens/request".format(
                request_delay, llm_client.otpm_budget(), llm_client.output_token_estimate()
            ),
            flush=True,
        )
        if protected_live_drafts:
            print(
                f"Existing live LLM drafts in {drafts_path}: {protected_live_drafts} (protected)",
                flush=True,
            )

    if offline and protected_live_drafts:
        print(
            f"Offline mode will NOT overwrite {drafts_path} "
            f"({protected_live_drafts} live LLM drafts). "
            f"Offline drafts are written to {OFFLINE_DRAFTS_FILE}.",
            flush=True,
        )

    for idx, record in enumerate(current_applications, start=1):
        application = record["data"]
        application_id = application["application_id"]

        results = rule_results_by_application.get(application_id, [])

        req_start = time.perf_counter()
        made_live_request = False

        if offline:
            print(f"\n[{idx}/{total_apps}] {application_id} | Generating offline draft...", flush=True)
            draft = generate_offline_draft(application, results)
            offline_fallback_drafts += 1
            status = "OFFLINE FALLBACK"
            drafts_by_id[application_id] = draft

        elif application_id in reusable_drafts:
            print(f"\n[{idx}/{total_apps}] {application_id} | Reusing existing LLM draft...", flush=True)
            draft = reusable_drafts[application_id]
            reused_llm_drafts += 1
            status = "REUSED LLM DRAFT"

        else:
            print(f"\n[{idx}/{total_apps}] {application_id} | Sending request to Groq...", flush=True)
            made_live_request = True
            try:
                draft = generate_ai_draft(application, results)

                if not isinstance(draft, dict) or draft.get("drafted_by") != "llm":
                    raise ValueError(
                        "Response was not identified as a valid LLM draft"
                    )

                live_groq_drafts += 1
                status = "LLM SUCCESS"
                drafts_by_id[application_id] = draft
                save_jsonl(
                    drafts_path,
                    [drafts_by_id[aid] for aid in ordered_ids if aid in drafts_by_id],
                )

            except Exception as error:
                failed_applications += 1
                print(
                    f"LLM generation failed for {application_id}: {error}",
                    flush=True
                )

                if require_llm:
                    raise RuntimeError(
                        f"Strict LLM mode failed for {application_id}: {error}"
                    ) from error

                offline_fallback_drafts += 1
                print("Generating offline fallback...", flush=True)

                draft = generate_offline_draft(application, results)
                status = "OFFLINE FALLBACK"
                drafts_by_id[application_id] = draft
                save_jsonl(
                    drafts_path,
                    [drafts_by_id[aid] for aid in ordered_ids if aid in drafts_by_id],
                )

        elapsed = time.perf_counter() - req_start

        print(
            f"{application_id} | {status} | {elapsed:.2f}s",
            flush=True
        )

        display_progress(
            idx,
            total_apps,
            live_groq_drafts + reused_llm_drafts,
            failed_applications,
            offline_fallback_drafts,
            draft_start
        )

        # Pace only after actual live Groq requests
        if made_live_request and idx < total_apps and request_delay > 0:
            remaining = request_delay - elapsed

            if remaining > 0:
                time.sleep(remaining)

    drafts = [drafts_by_id[aid] for aid in ordered_ids if aid in drafts_by_id]

    print("\n\nDraft generation finished.", flush=True)

    # Step 7: Prepare superseded records
    print("\n[7/9] Preparing superseded records...", flush=True)

    superseded_rows = []

    for record in superseded:
        superseded_rows.append({
            "application_id": record["data"].get("application_id", ""),
            "replaced_by": record.get("replaced_by", "")
        })

    # Step 8: Save output files
    print("[8/9] Saving output files...", flush=True)

    save_csv(
        os.path.join(output_folder, "rejected.csv"),
        ["line_number", "application_id", "reason"],
        rejected
    )

    save_csv(
        os.path.join(output_folder, "superseded.csv"),
        ["application_id", "replaced_by"],
        superseded_rows
    )

    rule_columns = [
        "application_id",
        "area_id",
        "check",
        "result",
        "detail"
    ]

    save_csv(
        os.path.join(output_folder, "rule_checks.csv"),
        rule_columns,
        rule_checks
    )

    if offline:
        save_jsonl(offline_drafts_path, drafts)
        if protected_live_drafts:
            print(
                f"Preserved {protected_live_drafts} live LLM drafts in {drafts_path}; "
                f"offline drafts saved to {offline_drafts_path}.",
                flush=True,
            )
        else:
            save_jsonl(drafts_path, drafts)
    else:
        save_jsonl(drafts_path, drafts)
        save_jsonl(live_archive_path, drafts)

    # Step 9: Display results
    print("[9/9] Pipeline completed.", flush=True)

    total_minutes = (time.perf_counter() - pipeline_start) / 60.0

    print("\n========== PIPELINE SUMMARY ==========")
    print(f"Total applications: {total_apps}")
    print(f"Rejected applications: {len(rejected)}")
    print(f"Superseded applications: {len(superseded)}")
    print(f"Rule check rows: {len(rule_checks)}")
    print(f"Drafts generated: {len(drafts)}")
    print("--------------------------------------")
    print(f"Successful live Groq drafts: {live_groq_drafts}")
    print(f"Reused existing LLM drafts: {reused_llm_drafts}")
    print(f"Offline fallback drafts: {offline_fallback_drafts}")
    print(f"Failed LLM requests: {failed_applications}")
    print(f"Total processing time: {total_minutes:.2f} minutes")
    if offline:
        print(f"Offline draft file: {offline_drafts_path}")
    else:
        print(f"Live draft file: {drafts_path}")
        print(f"Live archive: {live_archive_path}")
    print("======================================")
