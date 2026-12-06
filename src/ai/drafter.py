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


def clean_text(value):
    """Return trimmed string or empty string."""
    return value.strip() if isinstance(value, str) else ""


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


def parse_ai_json(response_text):
    """Strip optional code fences, parse JSON, and validate required draft keys."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", response_text.strip()).strip()
    data = json.loads(cleaned)

    if not isinstance(data, dict):
        raise ValueError("LLM response must be a JSON object.")

    required = ("tags", "summary", "suggested_areas", "questions_for_staff")
    missing = [key for key in required if key not in data]
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(missing)}")

    if (
        not isinstance(data["tags"], list)
        or not isinstance(data["summary"], str)
        or not isinstance(data["suggested_areas"], list)
        or not isinstance(data["questions_for_staff"], list)
    ):
        raise ValueError("LLM response fields have invalid types.")

    return data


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

    # Send only drafting fields; exclude personal contact details.
    payload = {
        "experience": experience,
        "project_idea": project_idea,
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

    system_prompt = (
        "You help staff review workshop applications. Do not approve or reject applicants.\n"
        "Return ONLY valid JSON with keys: tags, summary, suggested_areas, questions_for_staff.\n"
        f"Allowed tags: {', '.join(ALLOWED_TAGS)}.\n"
        "Only suggest areas present in requested_areas, each with {area_id, reason}.\n"
        "Do not invent skills or experience."
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": json.dumps(payload)},
    ]

    response_text = generate_llm_response(
        messages,
        response_format={"type": "json_object"},
    )

    try:
        ai_result = parse_ai_json(response_text)
    except (json.JSONDecodeError, ValueError) as err:
        # Make at most one retry for invalid JSON output.
        retry_messages = messages + [
            {"role": "assistant", "content": response_text},
            {
                "role": "user",
                "content": f"Invalid JSON ({err}). Return ONLY valid JSON with keys: tags, summary, suggested_areas, questions_for_staff.",
            },
        ]
        retry_text = generate_llm_response(
            retry_messages,
            response_format={"type": "json_object"},
        )
        ai_result = parse_ai_json(retry_text)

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
