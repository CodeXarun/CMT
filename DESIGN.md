# Design Document

**CMT Application Processing and Staff Review System**

AI model: `qwen/qwen3.8-27b` through Groq.

---

## 1. Purpose

The system helps staff review applications more easily. It checks application data, identifies duplicate submissions, runs eligibility rules, and creates an AI-generated draft for each application.

The AI draft is only a suggestion. Staff make the final decision.

## 2. System Overview

The project has four main parts:

- **Python backend:** Reads applications, validates data, removes duplicates, and checks eligibility.
- **AI service:** Creates a short summary, tags, and suggested questions.
- **React dashboard:** Lets staff review applications and record decisions.
- **SQLite database:** Stores staff decisions and their history.

Generated files are stored in the root `output/` directory.

## 3. How It Works

The system processes applications in the following steps:

1. **Read and validate applications.** The pipeline reads `applications.jsonl`. Invalid records are written to `rejected.csv` instead of stopping the process.
2. **Remove duplicates.** Applications are matched using email or phone number. The newest submission is kept, and older submissions are recorded in `superseded.csv`.
3. **Check eligibility.** Python checks the requested areas against `areas.json`. Checks include area status, age, guardian requirements, induction validity, and availability. Results are saved in `rule_checks.csv`.
4. **Generate an AI draft.** The model creates a summary, tags, suggested areas, and questions for staff. Python validates the response and adds review information.
5. **Save outputs.** The pipeline writes the drafts and CSV reports to `output/`. Offline runs use a separate draft file so they do not overwrite live AI drafts.
6. **Review applications.** Staff open the dashboard, inspect the application, rule results, and AI draft, then record their own decision.
7. **Evaluate the model.** The evaluation script compares model drafts with labelled examples and reports accuracy-related metrics and response time.

## 4. What Is Sent to the AI Model?

Only information needed to prepare a useful application summary is sent to the model.

| Information sent | Why it is needed |
|---|---|
| `experience` | Helps identify relevant skills and create the summary. |
| `project_idea` | Helps understand the applicant's interests and prepare useful questions. |
| `requested_areas` | Helps keep suggestions relevant to the areas the applicant selected. |
| `rule_results` | Gives the model the results of Python's eligibility checks, so it does not need to calculate them again. |

Personal details such as the applicant's name, email, phone number, date of birth, guardian details, and emergency contact are not sent to the model.

The model returns a JSON response containing:

- Tags.
- A short summary.
- Suggested areas with reasons.
- Questions for staff.

Python checks the response, removes invalid tags or areas, and calculates `needs_review` and `review_reasons`. These review fields are not decided by the AI model.

The model is `qwen/qwen3.8-27b`, accessed through Groq's OpenAI-compatible API. Requests use JSON output and token-aware rate limiting.

## 5. What Is Left to a Person?

The AI does not accept or reject applicants. It only prepares a draft to help staff review applications.

Staff must:

- Read the original application.
- Check the eligibility results.
- Review the AI-generated suggestions.
- Decide what action to take.

The dashboard provides three decisions:

1. **Book an induction**
2. **Ask for more information**
3. **Decline**

Staff provide a reason where required. Decisions are stored in SQLite, and previous decisions remain available in the decision history. The dashboard also supports exporting decisions to CSV.

## 6. What the System Does Not Handle

The current implementation has some limitations:

- **No automatic final decisions:** Staff are responsible for every final application decision.
- **AI suggestions can be wrong:** Tags and summaries need human review. Evaluation results show that model output is not always consistent.
- **Limited review flags:** The `needs_review` logic focuses on rule failures and missing information. It does not cover every possible concern, such as safety notes or prompt injection.
- **Contact-based duplicate detection:** Two submissions from the same person may not be matched if they use different contact details.
- **Fixed availability reference:** Availability is checked against the configured reference period, not a live calendar.
- **No authentication or staff roles:** The current application does not verify staff identities or restrict decisions by role.
- **No actual induction scheduling:** Booking an induction records staff intent; it does not reserve a real slot or check capacity.
- **Model rate limits:** Live AI processing takes time and depends on the provider's usage limits.

---

## 7. Summary

The system combines Python-based validation and eligibility checks with AI-generated review drafts. It helps staff organize and understand applications, but it does not replace human judgement. Staff remain responsible for reviewing the information and making the final decision.
