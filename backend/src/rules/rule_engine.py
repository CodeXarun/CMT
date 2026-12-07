from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


# Results written to rule_checks.csv. "unclear" means the rule could not be
# judged from the data supplied (missing timezone, unreadable date, ...).
PASS = "pass"
FAIL = "fail"
UNCLEAR = "unclear"


def calculate_age(dob, as_of):

    birth_date = date.fromisoformat(dob)

    age = as_of.year - birth_date.year

    if (as_of.month, as_of.day) < (birth_date.month, birth_date.day):
        age -= 1

    return age


def _induction_window(completed, as_of):
    """Return the expiry date one year after an induction was completed."""

    try:
        return completed.replace(year=completed.year + 1)
    except ValueError:
        # 29 February: use the 28th in the following year.
        return completed.replace(year=completed.year + 1, day=28)


def induction_result(application, required_induction, as_of):
    """Judge one required induction and explain the verdict for rule_checks.csv."""

    entries = application.get("inductions")
    matching = None

    if isinstance(entries, list):
        for induction in entries:
            if isinstance(induction, dict) and induction.get("induction") == required_induction:
                matching = induction
                break

    if matching is None:
        return FAIL, "No {} induction is on record.".format(required_induction)

    raw_completed = matching.get("completed_on")
    try:
        completed = date.fromisoformat(raw_completed)
    except (ValueError, TypeError):
        return (
            UNCLEAR,
            "The {} induction date on record is missing or unreadable.".format(required_induction),
        )

    expiry_date = _induction_window(completed, as_of)

    if completed <= as_of <= expiry_date:
        return (
            PASS,
            "{} completed on {} and valid until {}.".format(
                required_induction, completed.isoformat(), expiry_date.isoformat()
            ),
        )

    return (
        FAIL,
        "{} completed on {} is outside the 12-month validity window (expired {}).".format(
            required_induction, completed.isoformat(), expiry_date.isoformat()
        ),
    )


def check_induction(application, required_induction, as_of):
    """True when a valid induction is already on record."""

    return induction_result(application, required_induction, as_of)[0] == PASS


def availability_result(application, area, slot_timezone):
    """Judge the 60-minute availability overlap and explain the verdict."""

    availability = application.get("availability")

    if not isinstance(availability, dict) or not availability:
        return UNCLEAR, "The application has no availability information."

    timezone_name = availability.get("timezone")
    if not timezone_name or not isinstance(timezone_name, str):
        return UNCLEAR, "The availability has no timezone, so windows cannot be compared."

    if not slot_timezone or not isinstance(slot_timezone, str):
        return UNCLEAR, "areas.json has no slot_timezone, so windows cannot be compared."

    try:
        applicant_tz = ZoneInfo(timezone_name)
        area_tz = ZoneInfo(slot_timezone)
        utc_tz = ZoneInfo("UTC")
    except (ZoneInfoNotFoundError, ValueError, TypeError, KeyError):
        return (
            UNCLEAR,
            "Timezone '{}' could not be loaded, so windows cannot be compared.".format(timezone_name),
        )

    windows = availability.get("windows")
    open_slots = area.get("open_slots")

    if not isinstance(windows, list) or not windows:
        return UNCLEAR, "The availability has no working windows."

    if not isinstance(open_slots, list) or not open_slots:
        return UNCLEAR, "The area has no open slots defined in areas.json."

    days = {
        "Mon": 0, "Tue": 1, "Wed": 2,
        "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6
    }

    # Use a fixed reference week (Monday of the week containing 2026-12-01).
    as_of = date(2026, 12, 1)
    monday = as_of - timedelta(days=as_of.weekday())

    for window in windows:
        if not isinstance(window, dict):
            continue

        window_day = window.get("day")
        window_from = window.get("from")
        window_to = window.get("to")

        if window_day not in days or not window_from or not window_to:
            continue

        try:
            window_date = monday + timedelta(days=days[window_day])
            start_time = datetime.strptime(window_from, "%H:%M").time()
            end_time = datetime.strptime(window_to, "%H:%M").time()
        except (ValueError, TypeError):
            continue

        applicant_start = datetime.combine(
            window_date, start_time, tzinfo=applicant_tz
        )
        applicant_end = datetime.combine(
            window_date, end_time, tzinfo=applicant_tz
        )
        if applicant_end < applicant_start:
            applicant_end += timedelta(days=1)

        applicant_start_utc = applicant_start.astimezone(utc_tz)
        applicant_end_utc = applicant_end.astimezone(utc_tz)

        for slot in open_slots:
            if not isinstance(slot, (list, tuple)) or len(slot) != 3:
                continue

            slot_day, slot_from, slot_to = slot
            if slot_day not in days or not slot_from or not slot_to:
                continue

            try:
                slot_date = monday + timedelta(days=days[slot_day])
                slot_start_time = datetime.strptime(slot_from, "%H:%M").time()
                slot_end_time = datetime.strptime(slot_to, "%H:%M").time()
            except (ValueError, TypeError):
                continue

            area_start = datetime.combine(
                slot_date, slot_start_time, tzinfo=area_tz
            )
            area_end = datetime.combine(
                slot_date, slot_end_time, tzinfo=area_tz
            )
            if area_end < area_start:
                area_end += timedelta(days=1)

            area_start_utc = area_start.astimezone(utc_tz)
            area_end_utc = area_end.astimezone(utc_tz)

            # Check -7, 0, and +7 day shifts so recurring weekly schedules
            # still match when timezone conversion crosses the week boundary.
            for day_shift in (-7, 0, 7):
                shifted_start = applicant_start_utc + timedelta(days=day_shift)
                shifted_end = applicant_end_utc + timedelta(days=day_shift)

                overlap_start = max(shifted_start, area_start_utc)
                overlap_end = min(shifted_end, area_end_utc)

                if (overlap_end - overlap_start).total_seconds() >= 3600:
                    return (
                        PASS,
                        "Availability overlaps an open slot by at least 60 minutes.",
                    )

    return FAIL, "No availability window overlaps an open slot by at least 60 minutes."


def check_availability(application, area, slot_timezone):
    """True when the applicant's availability overlaps an open slot by 60+ minutes."""

    return availability_result(application, area, slot_timezone)[0] == PASS


def _age_result(applicant, guardian, area, as_of):
    """Judge min_age and the guardian requirement together.

    Both are age conditions from areas.json, so they share the single `age` row
    required by the output format; the detail explains which part failed.
    """

    try:
        age = calculate_age(applicant["date_of_birth"], as_of)
    except (ValueError, TypeError, KeyError):
        return None, UNCLEAR, "Date of birth is missing or unreadable, so age cannot be checked."

    min_age = area["min_age"]
    guardian_below = area["guardian_below"]

    if age < min_age:
        return age, FAIL, "Age {} is below the area minimum age of {}.".format(age, min_age)

    guardian_name = ""
    if isinstance(guardian, dict) and isinstance(guardian.get("name"), str):
        guardian_name = guardian["name"].strip()

    if age < guardian_below and not guardian_name:
        return (
            age,
            FAIL,
            "Age {} is below {}, and no named guardian is on the application.".format(
                age, guardian_below
            ),
        )

    if age < guardian_below:
        return (
            age,
            PASS,
            "Age {} is at least {}, and guardian {} is on record.".format(
                age, min_age, guardian_name
            ),
        )

    return age, PASS, "Age {} meets the area minimum age of {}.".format(age, min_age)


def check_application_rules(application, areas_data):
    """Check every requested area and return one result per application/area pair.

    Each result keeps the boolean ``checks`` used by the drafting layer and adds
    ``rows``: the (application_id, area_id, check, result, detail) records that
    are written to rule_checks.csv.
    """

    results = []

    as_of = date.fromisoformat(areas_data["as_of"])
    slot_timezone = areas_data["slot_timezone"]

    applicant = application.get("applicant", {})
    guardian = application.get("guardian")
    application_id = application["application_id"]

    for area_id in application.get("requested_areas", []):

        area = next(
            (a for a in areas_data["areas"]
             if a["area_id"] == area_id),
            None
        )

        if area is None:
            results.append({
                "application_id": application_id,
                "area_id": area_id,
                "eligible": False,
                "checks": {"area_exists": False},
                "rows": [{
                    "application_id": application_id,
                    "area_id": area_id,
                    "check": "area_open",
                    "result": UNCLEAR,
                    "detail": "Area {} is not listed in areas.json.".format(area_id),
                }],
            })
            continue

        status_ok = area["status"] == "open"

        age, age_result, age_detail = _age_result(applicant, guardian, area, as_of)

        guardian_ok = (
            age is not None
            and (
                age >= area["guardian_below"]
                or (
                    isinstance(guardian, dict)
                    and bool(
                        isinstance(guardian.get("name"), str)
                        and guardian["name"].strip()
                    )
                )
            )
        )

        induction_result_text, induction_detail = induction_result(
            application, area["induction"], as_of
        )

        availability_result_text, availability_detail = availability_result(
            application, area, slot_timezone
        )

        checks = {
            "age": age is not None and age >= area["min_age"],
            "guardian": guardian_ok,
            "induction": induction_result_text == PASS,
            "status": status_ok,
            "availability": availability_result_text == PASS,
        }

        # A closed area only reports its area_open row: the other rules cannot
        # grant access to an area that is not taking new people.
        if not status_ok:
            rows = [{
                "application_id": application_id,
                "area_id": area_id,
                "check": "area_open",
                "result": FAIL,
                "detail": "Area {} has status '{}', not 'open'.".format(
                    area_id, area["status"]
                ),
            }]
        else:
            rows = [
                {
                    "application_id": application_id,
                    "area_id": area_id,
                    "check": "area_open",
                    "result": PASS,
                    "detail": "Area {} is open for new applicants.".format(area_id),
                },
                {
                    "application_id": application_id,
                    "area_id": area_id,
                    "check": "age",
                    "result": age_result,
                    "detail": age_detail,
                },
                {
                    "application_id": application_id,
                    "area_id": area_id,
                    "check": "induction",
                    "result": induction_result_text,
                    "detail": induction_detail,
                },
                {
                    "application_id": application_id,
                    "area_id": area_id,
                    "check": "availability",
                    "result": availability_result_text,
                    "detail": availability_detail,
                },
            ]

        results.append({
            "application_id": application_id,
            "area_id": area_id,
            "eligible": all(checks.values()),
            "checks": checks,
            "rows": rows,
        })

    return results
