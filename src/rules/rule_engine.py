
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def calculate_age(dob, as_of):

    birth_date = date.fromisoformat(dob)

    age = as_of.year - birth_date.year

    if (as_of.month, as_of.day) < (birth_date.month, birth_date.day):
        age -= 1

    return age


def check_induction(application, required_induction, as_of):

    for induction in application.get("inductions", []):

        if induction.get("induction") == required_induction:

            completed = date.fromisoformat(induction["completed_on"])

            try:
                expiry_date = completed.replace(year=completed.year + 1)
            except ValueError:
                expiry_date = completed.replace(
                    year=completed.year + 1, day=28
                )

            if completed <= as_of <= expiry_date:
                return True

    return False


def check_availability(application, area, slot_timezone):

    availability = application.get("availability")
    if not isinstance(availability, dict):
        return False

    timezone_name = availability.get("timezone")
    if not timezone_name or not isinstance(timezone_name, str):
        return False

    if not slot_timezone or not isinstance(slot_timezone, str):
        return False

    try:
        applicant_tz = ZoneInfo(timezone_name)
        area_tz = ZoneInfo(slot_timezone)
        utc_tz = ZoneInfo("UTC")
    except (ZoneInfoNotFoundError, ValueError, TypeError, KeyError):
        return False

    windows = availability.get("windows")
    open_slots = area.get("open_slots")
    if not isinstance(windows, list) or not isinstance(open_slots, list):
        return False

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
                    return True

    return False


def check_application_rules(application, areas_data):

    results = []

    as_of = date.fromisoformat(areas_data["as_of"])
    slot_timezone = areas_data["slot_timezone"]

    applicant = application.get("applicant", {})
    guardian = application.get("guardian")

    for area_id in application.get("requested_areas", []):

        area = next(
            (a for a in areas_data["areas"]
             if a["area_id"] == area_id),
            None
        )

        if area is None:
            results.append({
                "application_id": application["application_id"],
                "area_id": area_id,
                "eligible": False,
                "checks": {"area_exists": False}
            })
            continue

        age = None

        try:
            age = calculate_age(
                applicant["date_of_birth"], as_of
            )
            age_ok = age >= area["min_age"]
        except (ValueError, TypeError, KeyError):
            age_ok = False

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

        induction_ok = check_induction(
            application, area["induction"], as_of
        )

        status_ok = area["status"] == "open"

        availability_ok = check_availability(
            application, area, slot_timezone
        )

        checks = {
            "age": age_ok,
            "guardian": guardian_ok,
            "induction": induction_ok,
            "status": status_ok,
            "availability": availability_ok
        }

        results.append({
            "application_id": application["application_id"],
            "area_id": area_id,
            "eligible": all(checks.values()),
            "checks": checks
        })

    return results
