
import os
import json
import csv

from src.pipeline.reader import read_applications
from src.pipeline.validator import validate_application
from src.pipeline.deduplicator import deduplicate_applications
from src.rules.rule_engine import check_application_rules
from src.ai.drafter import generate_offline_draft, generate_ai_draft


def save_csv(file_path, columns, rows):
    with open(file_path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def save_jsonl(file_path, records):
    with open(file_path, "w", encoding="utf-8") as file:
        for record in records:
            file.write(json.dumps(record, ensure_ascii=False) + "\n")


def process_applications(input_folder, output_folder, offline=False):

    os.makedirs(output_folder, exist_ok=True)

    # Step 1: Read applications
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
    current_applications, superseded = deduplicate_applications(
        valid_applications
    )

    # Step 4: Load area rules
    areas_file = os.path.join(input_folder, "areas.json")

    with open(areas_file, "r", encoding="utf-8") as file:
        areas_data = json.load(file)

    # Step 5: Check application rules
    rule_checks = []
    rule_results_by_application = {}

    for record in current_applications:
        application = record["data"]

        results = check_application_rules(application, areas_data)

        rule_results_by_application[
            application["application_id"]
        ] = results

        for result in results:
            row = {
                "application_id": result["application_id"],
                "area_id": result["area_id"],
                "eligible": result["eligible"]
            }

            row.update(result["checks"])
            rule_checks.append(row)

    # Step 6: Generate drafts using Groq LLM or offline mode
    drafts = []
    ai_failures = 0

    for record in current_applications:
        application = record["data"]
        application_id = application["application_id"]

        results = rule_results_by_application.get(application_id, [])

        if offline:
            draft = generate_offline_draft(application, results)
        else:
            try:
                draft = generate_ai_draft(application, results)
            except Exception as error:
                ai_failures += 1
                print(
                    f"LLM request failed for application {application_id}: {error}"
                )
                print("Using offline draft instead.")

                draft = generate_offline_draft(application, results)

        drafts.append(draft)

    # Step 7: Prepare superseded records
    superseded_rows = []

    for record in superseded:
        superseded_rows.append({
            "line_number": record["line_number"],
            "application_id": record["data"].get("application_id", "")
        })

    # Step 8: Save output files
    save_csv(
        os.path.join(output_folder, "rejected.csv"),
        ["line_number", "application_id", "reason"],
        rejected
    )

    save_csv(
        os.path.join(output_folder, "superseded.csv"),
        ["line_number", "application_id"],
        superseded_rows
    )

    rule_columns = [
        "application_id",
        "area_id",
        "eligible",
        "area_exists",
        "age",
        "guardian",
        "induction",
        "status",
        "availability"
    ]

    save_csv(
        os.path.join(output_folder, "rule_checks.csv"),
        rule_columns,
        rule_checks
    )

    save_jsonl(
        os.path.join(output_folder, "drafts.jsonl"),
        drafts
    )

    # Step 9: Display results
    print("\nApplication processing completed!")
    print("Valid applications:", len(current_applications))
    print("Rejected applications:", len(rejected))
    print("Superseded applications:", len(superseded))
    print("Rule checks:", len(rule_checks))
    print("Drafts generated:", len(drafts))

    if offline:
        print("Drafting mode: OFFLINE")
    else:
        print("Drafting mode: GROQ LLM with offline fallback")
        print("LLM failures:", ai_failures)
