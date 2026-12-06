
import json


def read_applications(file_path="information/applications.jsonl"):

    applications = []
    errors = []

    with open(file_path, "r", encoding="utf-8") as file:

        for line_number, line in enumerate(file, start=1):

            if not line.strip():
                continue

            try:
                application = json.loads(line)

                if not isinstance(application, dict):
                    raise ValueError("Application must be a JSON object")

                applications.append({
                    "line_number": line_number,
                    "data": application
                })

            except (json.JSONDecodeError, ValueError) as error:
                errors.append({
                    "line_number": line_number,
                    "reason": str(error)
                })

    return applications, errors
