
from datetime import datetime, timezone


def get_person_id(application):

    applicant = application.get("applicant", {})

    email = applicant.get("email")
    phone = applicant.get("phone")

    if email and isinstance(email, str) and email.strip():
        return email.strip().lower()

    if phone and isinstance(phone, str) and phone.strip():
        return "".join(c for c in phone if c.isdigit())

    return None


def get_submission_date(application):

    submitted_at = application.get("submitted_at")

    try:
        if submitted_at.endswith("Z"):
            submitted_at = submitted_at.replace("Z", "+00:00")

        date = datetime.fromisoformat(submitted_at)

        if date.tzinfo is None:
            date = date.replace(tzinfo=timezone.utc)

        return date.astimezone(timezone.utc)

    except (ValueError, TypeError, AttributeError):
        return datetime.min.replace(tzinfo=timezone.utc)


def deduplicate_applications(applications):

    people = {}

    for record in applications:

        application = record["data"]
        person_id = get_person_id(application)

        if not person_id:
            person_id = "application_" + str(record["line_number"])

        if person_id not in people:
            people[person_id] = []

        people[person_id].append(record)

    current_applications = []
    superseded_applications = []

    for records in people.values():

        records.sort(
            key=lambda record: (
                get_submission_date(record["data"]),
                record["line_number"]
            )
        )

        newest = records[-1]
        current_applications.append(newest)

        for older in records[:-1]:
            # Record which application replaced this one (superseded.csv).
            replaced = dict(older)
            replaced["replaced_by"] = newest["data"].get("application_id", "")
            superseded_applications.append(replaced)

    return current_applications, superseded_applications
