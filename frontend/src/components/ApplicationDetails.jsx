import { useEffect, useState } from "react";
import AIDraft from "./AIDraft.jsx";
import { StatusBadge } from "./ApplicationTable.jsx";
import DecisionForm from "./DecisionForm.jsx";
import RuleChecks from "./RuleChecks.jsx";

function decisionToStatus(decision) {
  if (decision === "book_induction") return "booked";
  if (decision === "request_info") return "needs_info";
  if (decision === "decline") return "declined";
  return "pending";
}

function decisionLabel(decision) {
  if (decision === "book_induction") return "Book Induction";
  if (decision === "request_info") return "Request More Information";
  if (decision === "decline") return "Decline Application";
  return decision;
}

const INITIAL_REVIEWED = {
  applicant: false,
  rules: false,
  draft: false,
};

export default function ApplicationDetails({
  detail,
  loading,
  submitting,
  onBack,
  onSubmitDecision,
}) {
  const [reviewed, setReviewed] = useState(INITIAL_REVIEWED);

  const appId = detail?.application?.application_id;
  useEffect(() => {
    setReviewed(INITIAL_REVIEWED);
  }, [appId]);

  if (loading) {
    return (
      <div className="bg-white border border-slate-200 rounded-xl p-12 text-center text-[15px] text-slate-500">
        Loading application details...
      </div>
    );
  }

  if (!detail || !detail.application) {
    return (
      <div className="bg-rose-50 border border-rose-200 text-rose-800 rounded-xl p-5 text-[15px]">
        Application details could not be loaded.
      </div>
    );
  }

  const app = detail.application;
  const applicant = app.applicant || {};
  const guardian = app.guardian;
  const availability = app.availability || {};
  const ec = app.emergency_contact || {};
  const inductions = app.inductions || [];
  const history = detail.decision_history || [];
  const ruleChecks = detail.rule_checks || [];
  const draft = detail.draft;

  const submittedText =
    (app.submitted_at || "").slice(0, 16).replace("T", " ") || "Not provided";
  const windowsText =
    (availability.windows || [])
      .map((w) => `${w.day} ${w.from}–${w.to}`)
      .join(", ") || "Not provided";

  const inductionsText =
    inductions.length > 0
      ? inductions.map((i) => `${i.induction} (${i.completed_on})`).join(", ")
      : "Not provided";

  const guardianText = guardian
    ? `${guardian.name || "Not provided"} (${guardian.relationship || "N/A"}, ${guardian.phone || guardian.email || "No contact"
    })`
    : "Not provided";

  const incompleteLabels = [];
  if (!reviewed.applicant) incompleteLabels.push("Applicant Information");
  if (!reviewed.rules) incompleteLabels.push("Business Rule Checks");
  if (!reviewed.draft) incompleteLabels.push("AI Recommendation");
  const allReviewed = incompleteLabels.length === 0;

  const failedRuleSummaries = [];
  ruleChecks.forEach((areaRule) => {
    const failed = (areaRule.checks || [])
      .filter((c) => c.result !== "pass")
      .map((c) => c.check);
    if (failed.length > 0) {
      failedRuleSummaries.push(
        `Area ${areaRule.area_id}: failed checks (${failed.join(", ")})`
      );
    }
  });
  const warnings = [...failedRuleSummaries, ...(draft?.review_reasons || [])];

  const applicantFields = [
    ["Applicant Name", applicant.name || "Not provided"],
    ["Email", applicant.email || "Not provided"],
    ["Phone", applicant.phone || "Not provided"],
    [
      "Date of Birth / Age",
      applicant.date_of_birth || applicant.stated_age != null
        ? `${applicant.date_of_birth || "Not provided"}${applicant.stated_age != null ? ` (stated: ${applicant.stated_age})` : ""
        }`
        : "Not provided",
    ],
    ["Guardian", guardianText],
    [
      "Requested Areas",
      (app.requested_areas || []).length > 0
        ? app.requested_areas.join(", ")
        : "Not provided",
    ],
    [
      "Availability",
      availability.timezone || (availability.windows || []).length > 0
        ? `${availability.timezone || ""} ${windowsText}`.trim()
        : "Not provided",
    ],
    ["Completed Inductions", inductionsText],
    [
      "Emergency Contact",
      ec.name
        ? `${ec.name} (${ec.relationship || "N/A"}, ${ec.phone || "Not provided"})`
        : "Not provided",
    ],
  ];

  return (
    <div className="max-w-[1140px] mx-auto space-y-8">
      {/* 1. Simple Application Header */}
      <div>
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900 mb-4 transition-colors"
        >
          <svg
            className="w-4 h-4"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
          >
            <polyline points="15 18 9 12 15 6" />
          </svg>
          <span>Back to applications</span>
        </button>

        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h1 className="text-[28px] font-semibold tracking-tight text-slate-900 leading-tight">
              {applicant.name || "Not provided"}
            </h1>
            <p className="text-sm text-slate-500 mt-1.5">
              Application ID:{" "}
              <span className="font-medium text-slate-700">{app.application_id}</span>
              {" · "}Submitted:{" "}
              <span className="font-medium text-slate-700">{submittedText}</span>
            </p>
          </div>

          <StatusBadge status={detail.status} />
        </div>
      </div>

      {/* 2. Applicant Information */}
      <section className="bg-white border border-slate-200 rounded-xl p-6 sm:p-8 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
        <h2 className="text-xl font-semibold text-slate-900 mb-6">
          Applicant Information
        </h2>

        <dl className="grid grid-cols-1 md:grid-cols-2 gap-x-10 gap-y-5">
          {applicantFields.map(([label, value]) => (
            <div key={label}>
              <dt className="text-sm font-medium text-slate-500">{label}</dt>
              <dd
                className={`text-[15px] mt-1 leading-relaxed break-words ${value === "Not provided" ? "text-slate-400" : "text-slate-900"
                  }`}
              >
                {value}
              </dd>
            </div>
          ))}
        </dl>

        <div className="mt-6 pt-6 border-t border-slate-200 grid grid-cols-1 md:grid-cols-2 gap-8">
          <div>
            <h3 className="text-sm font-medium text-slate-500 mb-1.5">Experience</h3>
            <p className="text-[15px] text-slate-800 leading-relaxed whitespace-pre-wrap">
              {app.experience || "Not provided"}
            </p>
          </div>
          <div>
            <h3 className="text-sm font-medium text-slate-500 mb-1.5">Project Idea</h3>
            <p className="text-[15px] text-slate-800 leading-relaxed whitespace-pre-wrap">
              {app.project_idea || "Not provided"}
            </p>
          </div>
        </div>

        <div className="mt-6 pt-5 border-t border-slate-200">
          <label className="inline-flex items-center gap-2.5 cursor-pointer select-none text-sm font-medium text-slate-700">
            <input
              type="checkbox"
              checked={reviewed.applicant}
              onChange={(e) =>
                setReviewed((prev) => ({ ...prev, applicant: e.target.checked }))
              }
              className="w-4 h-4 rounded border-slate-300 text-slate-900"
            />
            <span>I have reviewed the applicant information.</span>
          </label>
        </div>
      </section>

      {/* 3. Business Rule Checks */}
      <RuleChecks
        ruleChecks={ruleChecks}
        reviewed={reviewed.rules}
        onToggleReviewed={(val) => setReviewed((prev) => ({ ...prev, rules: val }))}
      />

      {/* 4. AI Recommendation */}
      <AIDraft
        draft={draft}
        reviewed={reviewed.draft}
        onToggleReviewed={(val) => setReviewed((prev) => ({ ...prev, draft: val }))}
      />

      {/* 5. Staff Decision */}
      <DecisionForm
        applicationId={app.application_id}
        applicantName={applicant.name || "Not provided"}
        allReviewed={allReviewed}
        incompleteLabels={incompleteLabels}
        warnings={warnings}
        onSubmitDecision={onSubmitDecision}
        submitting={submitting}
      />

      {/* 6. Decision History */}
      <section className="bg-white border border-slate-200 rounded-xl p-6 sm:p-8 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
        <div className="mb-5">
          <h2 className="text-xl font-semibold text-slate-900">Decision History</h2>
          <p className="text-sm text-slate-500 mt-1">
            Recorded staff decisions stored in SQLite.
          </p>
        </div>

        {history.length === 0 ? (
          <p className="text-[15px] text-slate-500">
            No staff decisions recorded yet.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-slate-200 text-sm font-medium text-slate-500">
                  <th className="py-3 pr-4">Decision</th>
                  <th className="py-3 px-4">Staff Member</th>
                  <th className="py-3 px-4">Reason</th>
                  <th className="py-3 pl-4">Date and Time</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100 text-[15px]">
                {history
                  .slice()
                  .reverse()
                  .map((entry, idx) => (
                    <tr key={`${entry.id || entry.timestamp}-${idx}`}>
                      <td className="py-3.5 pr-4 whitespace-nowrap">
                        <div className="flex items-center gap-2">
                          <StatusBadge status={decisionToStatus(entry.decision)} />
                          <span className="font-medium text-slate-900">
                            {decisionLabel(entry.decision)}
                          </span>
                        </div>
                      </td>
                      <td className="py-3.5 px-4 text-slate-700 whitespace-nowrap">
                        {entry.staff_id}
                      </td>
                      <td className="py-3.5 px-4 text-slate-700 leading-relaxed">
                        {entry.reason}
                        {entry.induction_datetime
                          ? ` (Induction: ${entry.induction_datetime})`
                          : ""}
                      </td>
                      <td className="py-3.5 pl-4 text-slate-500 text-sm whitespace-nowrap tabular-nums">
                        {entry.timestamp}
                      </td>
                    </tr>
                  ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
