export default function AIDraft({ draft, reviewed, onToggleReviewed }) {
  return (
    <section className="bg-white border border-slate-200 rounded-xl p-6 sm:p-8 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-5">
        <h2 className="text-xl font-semibold text-slate-900">AI Recommendation</h2>
        {draft && (
          <span className="inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium bg-slate-100 text-slate-600 border border-slate-200">
            {draft.drafted_by === "llm" ? "Groq LLM" : "Offline Fallback"}
          </span>
        )}
      </div>

      {!draft ? (
        <p className="text-[15px] text-slate-500">
          No AI recommendation is available for this application.
        </p>
      ) : (
        <div className="divide-y divide-slate-200/80 text-[15px] leading-relaxed">
          {/* Warning */}
          <div className="pb-5">
            <div className="bg-amber-50/80 border border-amber-200 text-amber-900 px-4 py-3 rounded-lg text-sm font-medium">
              AI-generated draft — requires human review. Final decisions must be made by staff.
            </div>
          </div>

          {/* Suggested Tags */}
          <div className="py-5">
            <h3 className="text-sm font-medium text-slate-500 mb-2.5">Suggested Tags</h3>
            {(draft.tags || []).length > 0 ? (
              <div className="flex flex-wrap gap-2">
                {draft.tags.map((tag) => (
                  <span
                    key={tag}
                    className="inline-block px-3 py-1 text-sm font-medium bg-slate-100 text-slate-800 rounded-md"
                  >
                    {tag}
                  </span>
                ))}
              </div>
            ) : (
              <p className="text-slate-500">No tags suggested.</p>
            )}
          </div>

          {/* Recommendation Summary */}
          <div className="py-5">
            <h3 className="text-sm font-medium text-slate-500 mb-2">
              Recommendation Summary
            </h3>
            <p className="text-slate-800">{draft.summary || "Not provided"}</p>
          </div>

          {/* Suggested Areas */}
          <div className="py-5">
            <h3 className="text-sm font-medium text-slate-500 mb-2.5">
              Suggested Areas
            </h3>
            {(draft.suggested_areas || []).length > 0 ? (
              <ul className="space-y-2 text-slate-700">
                {draft.suggested_areas.map((item) => (
                  <li key={item.area_id}>
                    <span className="font-semibold text-slate-900">{item.area_id}:</span>{" "}
                    {item.reason}
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-slate-500">No workshop areas suggested.</p>
            )}
          </div>

          {/* Evidence Quotes */}
          <div className="py-5">
            <h3 className="text-sm font-medium text-slate-500 mb-3">Evidence Quotes</h3>
            {(draft.evidence || []).length > 0 ? (
              <div className="space-y-3">
                {draft.evidence.map((ev, idx) => (
                  <blockquote
                    key={`${ev.field}-${idx}`}
                    className="border-l-2 border-slate-300 pl-4 text-slate-700"
                  >
                    <span className="text-sm font-medium text-slate-900 block mb-0.5">
                      {ev.field}
                    </span>
                    <span className="whitespace-pre-wrap">"{ev.quote}"</span>
                  </blockquote>
                ))}
              </div>
            ) : (
              <p className="text-amber-700">
                No evidence quotes were provided in this application.
              </p>
            )}
          </div>

          {/* Questions for Staff */}
          <div className="py-5">
            <h3 className="text-sm font-medium text-slate-500 mb-2.5">
              Questions for Staff
            </h3>
            {(draft.questions_for_staff || []).length > 0 ? (
              <ul className="space-y-2 text-slate-700 list-disc list-inside">
                {draft.questions_for_staff.map((q, idx) => (
                  <li key={idx}>{q}</li>
                ))}
              </ul>
            ) : (
              <p className="text-slate-500">No questions generated.</p>
            )}
          </div>

          {/* Review Requirements */}
          <div className="pt-5">
            <h3 className="text-sm font-medium text-slate-500 mb-2.5">
              Review Requirements
            </h3>
            <p className="text-slate-800 font-medium mb-2">
              {draft.needs_review
                ? "Flagged for staff review"
                : "No automated review flags"}
            </p>
            {(draft.review_reasons || []).length > 0 && (
              <ul className="space-y-1.5 text-slate-700 list-disc list-inside">
                {draft.review_reasons.map((reason, idx) => (
                  <li key={idx}>{reason}</li>
                ))}
              </ul>
            )}
            <p className="text-sm text-slate-400 mt-4">
              Drafted by {draft.drafted_by} · Model: {draft.model || "N/A (offline)"}
            </p>
          </div>
        </div>
      )}

      <div className="mt-6 pt-5 border-t border-slate-200">
        <label className="inline-flex items-center gap-2.5 cursor-pointer select-none text-sm font-medium text-slate-700">
          <input
            type="checkbox"
            checked={reviewed}
            onChange={(e) => onToggleReviewed(e.target.checked)}
            className="w-4 h-4 rounded border-slate-300 text-slate-900"
          />
          <span>
            I have reviewed the AI recommendation, evidence, and review requirements.
          </span>
        </label>
      </div>
    </section>
  );
}
