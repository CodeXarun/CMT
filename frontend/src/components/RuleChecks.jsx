const RESULT_STYLES = {
  pass: "bg-emerald-50 text-emerald-800 border-emerald-200",
  fail: "bg-rose-50 text-rose-800 border-rose-200",
  unclear: "bg-amber-50 text-amber-800 border-amber-200",
};

function resultStyle(result) {
  return RESULT_STYLES[result] || RESULT_STYLES.unclear;
}

export default function RuleChecks({ ruleChecks, reviewed, onToggleReviewed }) {
  return (
    <section className="bg-white border border-slate-200 rounded-xl p-6 sm:p-8 shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
      <div className="mb-5">
        <h2 className="text-xl font-semibold text-slate-900">Business Rule Checks</h2>
        <p className="text-sm text-slate-500 mt-1">
          Deterministic Python eligibility and availability checks per requested area.
        </p>
      </div>

      {!ruleChecks || ruleChecks.length === 0 ? (
        <p className="text-[15px] text-slate-500">
          No rule check results found for this application.
        </p>
      ) : (
        <div className="space-y-6">
          {ruleChecks.map((areaRule) => (
            <div key={areaRule.area_id}>
              <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-slate-200">
                <h3 className="text-base font-semibold text-slate-900">
                  Requested Area: {areaRule.area_id}
                </h3>
                <span
                  className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border ${areaRule.eligible
                      ? "bg-emerald-50 text-emerald-800 border-emerald-200"
                      : "bg-rose-50 text-rose-800 border-rose-200"
                    }`}
                >
                  {areaRule.eligible ? "Eligible" : "Not Eligible"}
                </span>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-200 text-sm font-medium text-slate-500">
                      <th className="py-3 pr-4">Check</th>
                      <th className="py-3 px-4">Result</th>
                      <th className="py-3 pl-4">Detail</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 text-[15px]">
                    {(areaRule.checks || []).map((check) => (
                      <tr
                        key={check.check}
                        className={check.result !== "pass" ? "bg-rose-50/40" : ""}
                      >
                        <td className="py-3.5 pr-4 font-medium text-slate-900 whitespace-nowrap">
                          {check.check}
                        </td>
                        <td className="py-3.5 px-4 whitespace-nowrap">
                          <span
                            className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border ${resultStyle(
                              check.result
                            )}`}
                          >
                            {(check.result || "unclear").toUpperCase()}
                          </span>
                        </td>
                        <td className="py-3.5 pl-4 text-slate-600 leading-relaxed">
                          {check.detail}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          ))}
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
          <span>I have reviewed all business rule check results.</span>
        </label>
      </div>
    </section>
  );
}
