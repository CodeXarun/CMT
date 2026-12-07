
def validate_application(application):

    errors = []

    # Check application ID
    application_id = application.get("application_id")

    if not isinstance(application_id, str) or not application_id.strip():
        errors.append("Missing or invalid application_id")

    # Check applicant details
    applicant = application.get("applicant")

    if not isinstance(applicant, dict):
        errors.append("Missing or invalid applicant details")

    else:
        # Check applicant name
        name = applicant.get("name")

        if not isinstance(name, str) or not name.strip():
            errors.append("Missing or invalid applicant name")

        # Check email or phone
        email = applicant.get("email")
        phone = applicant.get("phone")

        has_email = isinstance(email, str) and bool(email.strip())
        has_phone = isinstance(phone, str) and bool(phone.strip())

        if not has_email and not has_phone:
            errors.append("At least one valid contact method is required")

    # Check requested areas
    requested_areas = application.get("requested_areas")

    if not isinstance(requested_areas, list) or not requested_areas:
        errors.append("Missing or invalid requested areas")

    return len(errors) == 0, errors
