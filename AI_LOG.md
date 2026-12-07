# AI Usage Log

This document records the AI tools used during project development, how
they contributed to the implementation, and examples where AI-generated
suggestions were incorrect or required modification.

The examples below are based on the project's implementation, tests, and
development records. Items requiring personal confirmation are
explicitly marked.

------------------------------------------------------------------------

## 1. AI Tools Used

  -----------------------------------------------------------------------
  Tool                    Purpose                 Usage
  ----------------------- ----------------------- -----------------------
  **Freebuff (Codebuff)** Primary coding          Project scaffolding,
                          assistant               backend development,
                                                  frontend components,
                                                  debugging, testing, and
                                                  documentation.

  **Groq ---              Application AI model    Generates application
  `qwen/qwen3.8-27b`**                            summaries, tags, and
                                                  review suggestions. It
                                                  is also the model used
                                                  for the final live
                                                  output.

  **ChatGPT**             **\[Needs your          No repository evidence
                          confirmation\]**        currently confirms its
                                                  specific contribution.
                                                  Add the actual tasks if
                                                  it was used during
                                                  development.
  -----------------------------------------------------------------------

Other models were explored during development, including
`openai/gpt-oss-20b` and `allam-2-7b`. However, `qwen/qwen3.8-27b` was
selected for the successful live run and final model-generated
deliverables.

------------------------------------------------------------------------

## 2. How AI Helped During Development

### 2.1 Architecture and Design

AI assistance helped develop the modular backend architecture:

-   **Reader:** Reads application input files.
-   **Validator:** Checks application data and identifies invalid
    records.
-   **Deduplicator:** Identifies duplicate and superseded applications.
-   **Processor:** Coordinates the pipeline.
-   **Rule Engine:** Performs deterministic eligibility checks.
-   **AI Layer:** Generates application review drafts.

An important design decision was to keep eligibility calculations in
Python rather than allowing the AI model to make final eligibility
decisions.

### 2.2 Coding

AI assistance was used to draft and improve:

-   Offline draft generation.
-   Atomic JSONL writing.
-   Rule-engine timezone and availability logic.
-   React dashboard components.
-   Backend processing modules.

Generated code was reviewed, tested, and corrected during development.

### 2.3 Debugging

Freebuff helped investigate and resolve:

-   Groq HTTP 429 rate-limit errors.
-   Windows console encoding issues.
-   Groq rate-limit response headers.
-   Request retry and token-pacing behaviour.

The corrections are documented in `CHANGELOG.md`.

### 2.4 Testing

AI assistance contributed to the backend test suite containing 51 tests.

This included mocked API responses, allowing tests to verify application
behaviour without consuming actual Groq API quota.

### 2.5 Documentation

AI assistance was used to draft and organize:

-   `README.md`
-   `DESIGN.md`
-   `AI_LOG.md`
-   `CHANGELOG.md`

The documentation was checked against the actual source code and
assessment requirements.

------------------------------------------------------------------------

## 3. Cases Where AI Output Was Incorrect or Required Changes

The following examples describe issues identified during development and
the corrections made.

### 3.1 Fixed Request Delay Was Not Enough for Token Rate Limits

**What AI initially produced**

The first API client used a fixed delay:

``` python
time.sleep(4.5)
```

The assumption was that waiting between requests would keep API usage
within Groq's rate limits.

**What was wrong**

Groq enforced an output-token-per-minute (OTPM) limit, not just a
request-per-minute limit.

Because draft lengths varied, a fixed delay did not guarantee
compliance. The live run encountered HTTP 429 errors after 76 drafts.

**How the issue was identified**

-   Repeated HTTP 429 errors appeared in the console.
-   Requests recovered only after longer waiting periods.
-   Groq's error message and `x-ratelimit-*` response headers revealed
    the token limit.

**Final correction**

The API client in `backend/src/ai/llm_client.py` was improved with:

-   A rolling 60-second token-usage window.
-   Tracking of actual completion tokens.
-   Token reservations before requests.
-   An 800 OTPM safety budget.
-   Retry handling for rate-limit responses.
-   Exponential backoff and jitter for temporary failures.
-   A minimum request interval as an additional safeguard.

These changes were covered by reliability tests.

### 3.2 Unicode Progress Bar Caused a Windows Console Error

**What AI initially produced**

The pipeline used Unicode block characters to display progress:

``` python
█
░
```

**What was wrong**

Some Windows PowerShell consoles using `cp1252` encoding could not
display these characters.

This caused a `UnicodeEncodeError`, particularly when output was
redirected to a file.

**How the issue was identified**

The error was reproduced when running the pipeline with redirected
output. The traceback pointed to the progress-display code.

**Final correction**

The progress display was modified to:

-   Detect the console's output encoding.
-   Fall back to ASCII characters (`#` and `-`).
-   Handle encoding errors safely.
-   Use replacement handling for unsupported characters.

Regression tests were added to verify the behaviour.

### 3.3 Offline Execution Could Overwrite Live AI Drafts

**What AI initially produced**

The initial implementation used the same `drafts.jsonl` output path for
both live and offline pipeline executions.

**What was wrong**

Running the offline pipeline after a successful live run could overwrite
the actual model-generated drafts with deterministic offline drafts.

This risked destroying the main assessment deliverable.

**How the issue was identified**

The output-writing paths were reviewed before running the offline
pipeline. Both modes were found to share the same output path without
sufficient protection.

**Final correction**

The processor was updated to:

-   Detect existing live LLM drafts.
-   Write offline drafts separately to `drafts_offline.jsonl`.
-   Preserve live drafts in `drafts.jsonl`.
-   Maintain a live archive in `drafts_live.jsonl`.
-   Write successful drafts atomically.
-   Support `--require-llm` for strict live-model execution.

### 3.4 Incorrect Model Name in Documentation

**What AI initially produced**

Early project scaffolding and documentation referred to:

`openai/gpt-oss-120b`

**What was wrong**

The actual successful live run used:

`qwen/qwen3.8-27b`

The documentation therefore contained a model name that did not match
the generated output.

**How the issue was identified**

During final documentation review, the model name was compared across:

-   `output/drafts.jsonl`
-   `output/eval.md`
-   Environment configuration.
-   Project documentation.

**Final correction**

The documentation was updated to consistently identify
`qwen/qwen3.8-27b` as the production model.

The model is configured through the `LLM_MODEL` environment variable,
and each generated draft records its model name.

### 3.5 Eligibility Information Needed to Be Controlled by Python

**What AI initially produced**

The first design expected the AI model to generate fields such as:

-   `suggested_areas`
-   `needs_review`
-   `review_reasons`

**What was wrong**

The `needs_review` field represents an important review signal. Allowing
the model to determine it independently could produce inconsistent and
difficult-to-verify results.

**How the issue was identified**

The current implementation was reviewed, including:

-   `compute_review_flags`
-   `reconstruct_suggested_areas`
-   The system prompt's instruction not to approve or reject applicants.

**Note:** The initial design decision is inferred from the
implementation and requires author confirmation.

**Final correction**

Python now controls deterministic review information:

-   `needs_review` and `review_reasons` are computed from rule results
    and missing information.
-   Suggested areas are reconstructed from requested areas when
    necessary.
-   Evidence is copied from the original application fields.

The AI contributes descriptive draft content rather than making final
eligibility decisions.

### 3.6 Output Formats Did Not Initially Match the Assessment Brief

**What AI initially produced**

The first implementation used:

-   A wide-format `rule_checks.csv` with multiple boolean columns.
-   A `superseded.csv` containing `line_number` and `application_id`.

**What was wrong**

These formats did not match the output specification in the original
assessment PDF.

The required formats were:

**`rule_checks.csv`**

``` csv
application_id,area_id,check,result,detail
```

**`superseded.csv`**

``` csv
application_id,replaced_by
```

The rule-check file also required individual check rows with `pass`,
`fail`, or `unclear` results.

**How the issue was identified**

During final submission preparation, the original
`Problem_Statement.pdf` was reviewed and its output-format requirements
were compared with the actual CSV headers.

**Final correction**

The implementation was updated to:

-   Generate individual rule-check rows.
-   Use the required long-format CSV structure.
-   Use the required result values.
-   Update the API and dashboard to consume the new format.
-   Record the correct `replaced_by` field for superseded applications.

The new eligibility results were compared against the previous output,
with zero differences across all 242 application/area pairs.

The 205 successful live AI drafts were preserved and not regenerated.

------------------------------------------------------------------------

## 4. Development Guardrails and Lessons Learned

The corrections above resulted in several important safeguards:

1.  **Privacy:** Personal identifiers, contact details, dates of birth,
    guardian information, and induction dates are not sent to the AI
    model.
2.  **Evidence accuracy:** Evidence is copied directly from application
    data rather than being independently invented or paraphrased by the
    model.
3.  **Deterministic review flags:** `needs_review` and `review_reasons`
    are calculated in Python and can be checked against
    `rule_checks.csv`.
4.  **Output validation:** Unknown tags and non-requested areas are
    discarded after parsing.
5.  **Invalid AI responses:** Invalid JSON receives one repair attempt,
    followed by a deterministic fallback or a hard failure when
    `--require-llm` is enabled.
6.  **Human decision-making:** AI drafts are suggestions only. Final
    application decisions are made independently by staff through the
    review dashboard.

------------------------------------------------------------------------

## 5. Summary

AI tools helped accelerate project development, implementation,
debugging, testing, and documentation.

However, AI-generated code and suggestions were not accepted blindly.
Issues involving API rate limits, Windows encoding, output preservation,
model configuration, eligibility calculations, and assessment-specific
output formats were identified and corrected through implementation
reviews and testing.

The final system keeps deterministic eligibility checks in Python, uses
AI for drafting, and leaves final application decisions to human
reviewers.
