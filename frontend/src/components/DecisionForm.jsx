import { useState } from "react";

const DECISION_OPTIONS = [
  {
    key: "book_induction",
    title: "Book Induction",
    description: "Schedule an induction date and time.",
    dot: "bg-emerald-500",
  },
  {
    key: "request_info",
    title: "Request More Information",
    description: "Ask the applicant for missing details.",
    dot: "bg-amber-500",
  },
  {
    key: "decline",
    title: "Decline Application",
    description: "Decline with a documented reason.",
    dot: "bg-rose-500",
  },
];

export default function DecisionForm({
  applicationId,
  applicantName,
  allReviewed,
  incompleteLabels,
  warnings,
  onSubmitDecision,
  submitting,
}) {
  const [selectedAction, setSelectedAction] = useState(null);
  const [staffId, setStaffId] = useState("staff-1");
  const [inductionDatetime, setInductionDatetime] = useState("");
  const [bookNote, setBookNote] = useState("");
  const [infoReason, setInfoReason] = useState("");
  const [declineReason, setDeclineReason] = useState("");
  const [localError, setLocalError] = useState("");
  const [pendingDecision, setPendingDecision] = useState(null);

  function resetSelection() {
    setSelectedAction(null);
    setLocalError("");
    setPendingDecision(null);
  }

  async function confirmAndSubmit() {
    if (!pendingDecision || submitting) return;
    const ok = await onSubmitDecision({
      application_id: applicationId,
      decision: pendingDecision.decision,
      reason: pendingDecision.reason,
      induction_datetime: pendingDecision.induction_datetime,
      staff_id: staffId.trim() || "staff",
    });

    if (ok) {
      setInductionDatetime("");
      setBookNote("");
      setInfoReason("");
      setDeclineReason("");
      resetSelection();
    }
  }

  function handlePrepareSubmit(e) {
    e.preventDefault();
    if (submitting || !selectedAction || !allReviewed) return;
    setLocalError("");

    if (selectedAction === "book_induction") {
      if (!inductionDatetime) {
        setLocalError("Please select an induction date and time.");
        return;
      }
      setPendingDecision({
        decision: "book_induction",
        label: "Book Induction",
        reason: bookNote.trim(),
        induction_datetime: inductionDatetime,
      });
      return;
    }

    if (selectedAction === "request_info") {
      const msg = infoReason.trim();
      if (!msg) {
        setLocalError("Please enter a message before requesting more information.");
        return;
      }
      setPendingDecision({
        decision: "request_info",
        label: "Request More Information",
        reason: msg,
        induction_datetime: "",
      });
      return;
    }

    if (selectedAction === "decline") {
      const msg = declineReason.trim();
      if (!msg) {
        setLocalError("A reason is required when declining an application.");
        return;
      }
      setPendingDecision({
        decision: "decline",
        label: "Decline Application",
        reason: msg,
        induction_datetime: "",
      });
    }
  }

  return (
    <section className="bg-white border border-slate-200 rounded-xl p-6 sm:p-8 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
      <div className="mb-6">
        <h2 className="text-xl font-semibold text-slate-900">Staff Decision</h2>
        <p className="text-sm text-slate-500 mt-1">
          Select one decision option below to record a staff outcome.
        </p>
      </div>

      {!allReviewed && (
        <div className="mb-6 px-4 py-3 rounded-lg bg-amber-50/80 border border-amber-200 text-sm text-amber-900">
          Please confirm you have reviewed{" "}
          <strong>{incompleteLabels.join(", ")}</strong> above before submitting a
          decision.
        </div>
      )}

      {/* Three Horizontal Decision Cards */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        {DECISION_OPTIONS.map((option) => {
          const isSelected = selectedAction === option.key;
          return (
            <button
              key={option.key}
              type="button"
              disabled={!allReviewed}
              onClick={() => {
                setSelectedAction(option.key);
                setLocalError("");
              }}
              className={`text-left p-4 rounded-lg border transition-colors ${
                !allReviewed
                  ? "opacity-50 cursor-not-allowed bg-slate-50 border-slate-200"
                  : isSelected
                  ? "border-slate-900 bg-slate-50"
                  : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/60"
              }`}
            >
              <div className="flex items-center gap-2 mb-1">
                <span className={`w-2 h-2 rounded-full ${option.dot}`} />
                <span className="text-[15px] font-semibold text-slate-900">
                  {option.title}
                </span>
              </div>
              <p className="text-sm text-slate-500">{option.description}</p>
            </button>
          );
        })}
      </div>

      {/* Corresponding Form (Only when selected & reviewed) */}
      {allReviewed && selectedAction && (
        <form
          onSubmit={handlePrepareSubmit}
          className="mt-6 pt-6 border-t border-slate-200 space-y-5"
        >
          {localError && (
            <div className="px-4 py-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-sm">
              {localError}
            </div>
          )}

          <div>
            <label
              htmlFor="staff-id"
              className="block text-sm font-medium text-slate-700 mb-1.5"
            >
              Staff Identifier
            </label>
            <input
              id="staff-id"
              type="text"
              value={staffId}
              onChange={(e) => setStaffId(e.target.value)}
              placeholder="e.g. staff-1"
              className="w-full sm:w-72 px-3.5 py-2 text-[15px] border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-400"
            />
          </div>

          {selectedAction === "book_induction" && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1.5">
                  Induction Date &amp; Time
                </label>
                <input
                  type="datetime-local"
                  value={inductionDatetime}
                  onChange={(e) => setInductionDatetime(e.target.value)}
                  className="w-full px-3.5 py-2 text-[15px] border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-400"
                />
              </div>
              <div>
                <label className="block text-sm font-medium text-slate-700 mb-1.5">
                  Optional Note
                </label>
                <input
                  type="text"
                  value={bookNote}
                  onChange={(e) => setBookNote(e.target.value)}
                  placeholder="Optional booking note..."
                  className="w-full px-3.5 py-2 text-[15px] border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-400"
                />
              </div>
            </div>
          )}

          {selectedAction === "request_info" && (
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1.5">
                Message to Applicant
              </label>
              <textarea
                value={infoReason}
                onChange={(e) => setInfoReason(e.target.value)}
                placeholder="Enter message or missing details needed from applicant..."
                rows={3}
                className="w-full px-3.5 py-2.5 text-[15px] border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-400"
              />
            </div>
          )}

          {selectedAction === "decline" && (
            <div>
              <label className="block text-sm font-medium text-slate-700 mb-1.5">
                Reason for Declining (Required)
              </label>
              <textarea
                value={declineReason}
                onChange={(e) => setDeclineReason(e.target.value)}
                placeholder="Enter required reason for declining this application..."
                rows={3}
                className="w-full px-3.5 py-2.5 text-[15px] border border-slate-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-slate-900/10 focus:border-slate-400"
              />
            </div>
          )}

          <div className="flex items-center gap-3">
            <button
              type="submit"
              disabled={submitting}
              className={`px-4 py-2 text-sm font-medium rounded-lg text-white disabled:opacity-50 transition-colors ${
                selectedAction === "decline"
                  ? "bg-rose-700 hover:bg-rose-800"
                  : selectedAction === "request_info"
                  ? "bg-amber-700 hover:bg-amber-800"
                  : "bg-[#1E293B] hover:bg-slate-800"
              }`}
            >
              {submitting
                ? "Saving..."
                : selectedAction === "book_induction"
                ? "Confirm Booking"
                : selectedAction === "request_info"
                ? "Request Information"
                : "Decline Application"}
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={resetSelection}
              className="px-4 py-2 text-sm font-medium rounded-lg border border-slate-200 text-slate-700 bg-white hover:bg-slate-50"
            >
              Cancel
            </button>
          </div>
        </form>
      )}

      {/* Confirmation Modal */}
      {pendingDecision && (
        <div
          className="fixed inset-0 z-50 bg-slate-900/40 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
        >
          <div className="bg-white border border-slate-200 rounded-xl max-w-lg w-full p-6 shadow-lg space-y-4">
            <h3 className="text-lg font-semibold text-slate-900">
              Confirm Staff Decision
            </h3>

            <div className="bg-slate-50 border border-slate-200 rounded-lg p-4 text-sm space-y-2">
              <div>
                <span className="text-slate-500">Applicant:</span>{" "}
                <strong className="text-slate-900">{applicantName}</strong> ({applicationId})
              </div>
              <div>
                <span className="text-slate-500">Decision:</span>{" "}
                <strong className="text-slate-900">{pendingDecision.label}</strong>
              </div>
              {pendingDecision.induction_datetime && (
                <div>
                  <span className="text-slate-500">Induction Date/Time:</span>{" "}
                  <span>{pendingDecision.induction_datetime}</span>
                </div>
              )}
              {pendingDecision.reason && (
                <div>
                  <span className="text-slate-500">Reason / Note:</span>{" "}
                  <span>{pendingDecision.reason}</span>
                </div>
              )}
            </div>

            {warnings.length > 0 && (
              <div className="bg-amber-50 border border-amber-200 rounded-lg p-3.5 text-sm text-amber-900">
                <strong className="block mb-1">Outstanding Review Warnings:</strong>
                <ul className="list-disc list-inside space-y-0.5">
                  {warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              </div>
            )}

            <div className="flex justify-end gap-2.5 pt-2">
              <button
                type="button"
                disabled={submitting}
                onClick={() => setPendingDecision(null)}
                className="px-4 py-2 text-sm font-medium border border-slate-200 rounded-lg text-slate-700 bg-white hover:bg-slate-50"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={submitting}
                onClick={confirmAndSubmit}
                className={`px-4 py-2 text-sm font-medium rounded-lg text-white disabled:opacity-50 ${
                  pendingDecision.decision === "decline"
                    ? "bg-rose-700 hover:bg-rose-800"
                    : pendingDecision.decision === "request_info"
                    ? "bg-amber-700 hover:bg-amber-800"
                    : "bg-[#1E293B] hover:bg-slate-800"
                }`}
              >
                {submitting ? "Submitting..." : "Confirm Decision"}
              </button>
            </div>
          </div>
        </div>
      )}
    </section>
  );
}
