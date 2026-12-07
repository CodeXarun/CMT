import json
import os
import re

from src.ai.llm_client import generate_llm_response

ALLOWED_TAGS = [
    "woodworking",
    "electronics",
    "3d_printing",
    "laser_cutting",
    "textiles",
    "metalwork",
    "software",
    "repair",
]

AREA_DETAILS = {
    "WOOD": ("woodworking", "Woodshop"),
    "ELEC": ("electronics", "Electronics bench"),
    "PRINT3D": ("3d_printing", "3D printers"),
    "LASER": ("laser_cutting", "Laser cutter"),
    "TEXT": ("textiles", "Textiles studio"),
    "METAL": ("metalwork", "Metal shop"),
}


MAX_PROMPT_FIELD_CHARS = 2000


def clean_text(value):
    """Return trimmed string or empty string."""
    return value.strip() if isinstance(value, str) else ""


def truncate_for_prompt(text, max_chars=MAX_PROMPT_FIELD_CHARS):
    """Limit long text fields in the LLM prompt without altering original evidence."""
    if len(text) <= max_chars:
        return text
    return text[:max_chars] + "... [truncated]"


def build_evidence(experience, project_idea):
    """Copy exact quotes from the original application fields."""
    evidence = []
    if experience:
        evidence.append({"field": "experience", "quote": experience})
    if project_idea:
        evidence.append({"field": "project_idea", "quote": project_idea})
    return evidence


def compute_review_flags(rule_results, experience, project_idea):
    """Compute needs_review and review_reasons deterministically from Python rules."""
    reasons = []
    for result in rule_results or []:
        if not result.get("eligible", False):
            area_id = result.get("area_id", "")
            reasons.append(f"The requested area {area_id} has one or more unsuccessful rule checks.")

    if not experience and not project_idea:
        reasons.append("Both experience and project idea are missing.")

    return len(reasons) > 0, reasons


def reconstruct_suggested_areas(requested_areas, rule_results=None):
    """Build suggested_areas strictly from requested_areas and Python rule results."""
    rules_by_area = {
        r.get("area_id"): r
        for r in (rule_results or [])
        if isinstance(r, dict) and r.get("area_id")
    }
    reconstructed = []
    seen = set()
    for area_id in requested_areas or []:
        if area_id not in AREA_DETAILS or area_id in seen:
            continue
        seen.add(area_id)
        area_name = AREA_DETAILS[area_id][1]
        rule = rules_by_area.get(area_id)
        if rule is None:
            reason = f"Applicant requested {area_name}."
        elif rule.get("eligible", False):
            reason = f"Applicant requested {area_name} and passed deterministic rule checks."
        else:
            reason = f"Applicant requested {area_name}; deterministic rule checks require staff review."
        reconstructed.append({"area_id": area_id, "reason": reason})
    return reconstructed


def parse_ai_json(response_text, requested_areas=None, rule_results=None):
    """Strip optional code fences, parse JSON, and safely normalize required draft keys."""
    if not isinstance(response_text, str) or not response_text.strip():
        raise ValueError("LLM returned an empty response.")

    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", response_text.strip()).strip()
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            data = json.loads(cleaned[start : end + 1])
        else:
            raise

    if not isinstance(data, dict):
        raise ValueError("LLM response must be a JSON object.")

    # Summary cannot be fabricated; require a non-empty string.
    summary = data.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("Missing or invalid 'summary' field.")

    # Safely normalize optional/omitted list fields without fabricating content.
    tags = data.get("tags")
    if tags is None:
        tags = []
    elif not isinstance(tags, list):
        raise ValueError("LLM response field 'tags' must be a list.")

    questions = data.get("questions_for_staff")
    if questions is None:
        questions = []
    elif not isinstance(questions, list):
        raise ValueError("LLM response field 'questions_for_staff' must be a list.")

    suggested_areas = data.get("suggested_areas")
    if suggested_areas is None:
        suggested_areas = reconstruct_suggested_areas(requested_areas, rule_results)
    elif not isinstance(suggested_areas, list):
        raise ValueError("LLM response field 'suggested_areas' must be a list.")

    return {
        "tags": tags,
        "summary": summary.strip(),
        "suggested_areas": suggested_areas,
        "questions_for_staff": questions,
    }


def generate_offline_draft(application, rule_results=None):
    """Generate a deterministic staff-review draft without any API call."""
    applicant = application.get("applicant", {})
    application_id = application.get("application_id", "")
    experience = clean_text(application.get("experience"))
    project_idea = clean_text(application.get("project_idea"))
    requested_areas = application.get("requested_areas", [])
    text = f"{experience} {project_idea}".lower()

    tags = []
    for area_id in requested_areas:
        if area_id in AREA_DETAILS:
            tag = AREA_DETAILS[area_id][0]
            if tag not in tags:
                tags.append(tag)

    keywords = {
        "software": ["software", "coding", "programming", "website", "app"],
        "repair": ["repair", "fix", "fixing", "restore"],
        "woodworking": ["wood", "wooden", "carpentry"],
        "electronics": ["electronics", "circuit", "arduino", "sensor"],
        "3d_printing": ["3d print", "3d printer"],
        "laser_cutting": ["laser cutting", "laser cutter"],
        "textiles": ["sewing", "fabric", "textile", "stitching"],
        "metalwork": ["metal", "welding", "steel", "aluminium"],
    }
    for tag, words in keywords.items():
        if any(word in text for word in words) and tag not in tags:
            tags.append(tag)

    name = clean_text(applicant.get("name")) or "The applicant"
    if project_idea:
        summary = f"{name} proposes: {project_idea}"
        if experience:
            summary += f" Their experience: {experience}"
    elif experience:
        summary = f"{name} has shared the following experience: {experience}"
    else:
        summary = f"{name} has not provided experience or a project idea."

    suggested_areas = []
    for area_id in requested_areas:
        if area_id in AREA_DETAILS and all(a["area_id"] != area_id for a in suggested_areas):
            area_name = AREA_DETAILS[area_id][1]
            suggested_areas.append({
                "area_id": area_id,
                "reason": f"The applicant requested access to {area_name}.",
            })

    questions = []
    if not experience:
        questions.append("Could the applicant provide details about their previous experience?")
    if not project_idea:
        questions.append("Could the applicant explain what they want to create or work on?")

    needs_review, review_reasons = compute_review_flags(rule_results, experience, project_idea)

    return {
        "application_id": application_id,
        "tags": tags,
        "summary": summary,
        "suggested_areas": suggested_areas,
        "evidence": build_evidence(experience, project_idea),
        "questions_for_staff": questions,
        "needs_review": needs_review,
        "review_reasons": review_reasons,
        "drafted_by": "offline",
        "model": "",
    }


def generate_ai_draft(application, rule_results=None):
    """Generate a validated staff-review draft using Groq."""
    application_id = application.get("application_id", "")
    experience = clean_text(application.get("experience"))
    project_idea = clean_text(application.get("project_idea"))
    requested_areas = application.get("requested_areas", [])

    # Send only drafting fields; exclude personal contact details and cap long text.
    payload = {
        "experience": truncate_for_prompt(experience),
        "project_idea": truncate_for_prompt(project_idea),
        "requested_areas": [
            {"area_id": a, "area_name": AREA_DETAILS[a][1]}
            for a in requested_areas
            if a in AREA_DETAILS
        ],
        "rule_results": [
            {
                "area_id": r.get("area_id"),
                "eligible": r.get("eligible"),
                "checks": r.get("checks", {}),
            }
            for r in (rule_results or [])
        ],
    }

    # Prompt kept deliberately short: every input token counts against the
    # per-minute token budget, and concise output halves the OTPM cost per draft.
    system_prompt = (
        "You help staff review workshop applications. Write all text in English only.\n"
        "Do not approve or reject applicants.\n"
        "Return ONLY a valid JSON object with all four keys, none omitted (use [] if empty):\n"
        '{"tags": [...], "summary": "...", "suggested_areas": [{"area_id": "...", "reason": "..."}], "questions_for_staff": [...]}\n'
        f"Allowed tags: {', '.join(ALLOWED_TAGS)}. Use at most 4, only if clearly supported.\n"
        "suggested_areas: only area_ids from requested_areas, each with a short reason.\n"
        "summary: factual third person, at most 60 words.\n"
        "questions_for_staff: at most 3 short questions, only when genuinely needed.\n"
        "Do not invent skills, experience, or evidence."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(payload)},
    ]

    try:
        response_text = generate_llm_response(
            messages,
            response_format={"type": "json_object"},
        )
    except RuntimeError as err:
        # Some models (e.g. allam-2-7b) occasionally fail Groq's strict json_object validator (HTTP 400).
        if "status 400" in str(err) or "json_validate_failed" in str(err):
            response_text = generate_llm_response(messages, response_format=None)
        else:
            raise

    try:
        ai_result = parse_ai_json(response_text, requested_areas, rule_results)
    except (json.JSONDecodeError, ValueError) as err:
        # Make at most one retry for invalid JSON output.
        retry_messages = messages + [
            {"role": "assistant", "content": response_text},
            {
                "role": "user",
                "content": (
                    f"Invalid JSON ({err}). Return ONLY a valid JSON object in English with ALL FOUR keys: "
                    "tags, summary, suggested_areas, questions_for_staff."
                ),
            },
        ]
        retry_text = generate_llm_response(
            retry_messages,
            response_format={"type": "json_object"},
        )
        try:
            ai_result = parse_ai_json(retry_text, requested_areas, rule_results)
        except (json.JSONDecodeError, ValueError) as retry_err:
            raise ValueError(
                f"Unrepairable LLM response for {application_id}: {retry_err}"
            ) from retry_err

    tags = list(dict.fromkeys(
        t for t in ai_result["tags"] if isinstance(t, str) and t in ALLOWED_TAGS
    ))

    suggested_areas = []
    seen_areas = set()
    for item in ai_result["suggested_areas"]:
        if not isinstance(item, dict):
            continue
        area_id = item.get("area_id")
        reason = item.get("reason")
        if (
            area_id in requested_areas
            and area_id in AREA_DETAILS
            and area_id not in seen_areas
            and isinstance(reason, str)
            and reason.strip()
        ):
            seen_areas.add(area_id)
            suggested_areas.append({"area_id": area_id, "reason": reason.strip()})

    questions = [
        q.strip() for q in ai_result["questions_for_staff"]
        if isinstance(q, str) and q.strip()
    ]

    needs_review, review_reasons = compute_review_flags(rule_results, experience, project_idea)

    return {
        "application_id": application_id,
        "tags": tags,
        "summary": clean_text(ai_result.get("summary")),
        "suggested_areas": suggested_areas,
        "evidence": build_evidence(experience, project_idea),
        "questions_for_staff": questions,
        "needs_review": needs_review,
        "review_reasons": review_reasons,
        "drafted_by": "llm",
        "model": os.getenv("LLM_MODEL", "").strip(),
    }
