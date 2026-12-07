import { useEffect, useState } from "react";

export const STATUS_LABELS = {
  pending: "Pending Review",
  booked: "Booked",
  needs_info: "Needs Info",
  declined: "Declined",
};

const STATUS_STYLES = {
  pending: {
    pill: "bg-amber-50 text-amber-800 border-amber-200/80",
    dot: "bg-amber-500",
  },
  booked: {
    pill: "bg-emerald-50 text-emerald-800 border-emerald-200/80",
    dot: "bg-emerald-500",
  },
  needs_info: {
    pill: "bg-indigo-50 text-indigo-800 border-indigo-200/80",
    dot: "bg-indigo-500",
  },
  declined: {
    pill: "bg-rose-50 text-rose-800 border-rose-200/80",
    dot: "bg-rose-500",
  },
};

export function StatusBadge({ status }) {
  const label = STATUS_LABELS[status] || status;
  const style = STATUS_STYLES[status] || {
    pill: "bg-slate-100 text-slate-700 border-slate-200",
    dot: "bg-slate-400",
  };
  return (
    <span
      className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${style.pill}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${style.dot}`} />
      {label}
    </span>
  );
}

const PAGE_SIZE = 20;

export default function ApplicationTable({
  applications,
  totalCount,
  areas,
  query,
  statusFilter,
  areaFilter,
  loading,
  onQueryChange,
  onStatusChange,
  onAreaChange,
  onReset,
  onSelectApp,
}) {
  const [page, setPage] = useState(1);

  useEffect(() => {
    setPage(1);
  }, [query, statusFilter, areaFilter, applications.length]);

  const totalPages = Math.max(1, Math.ceil(applications.length / PAGE_SIZE));
  const safePage = Math.min(page, totalPages);
  const startIdx = (safePage - 1) * PAGE_SIZE;
  const pageItems = applications.slice(startIdx, startIdx + PAGE_SIZE);
  const hasFilters = Boolean(query || statusFilter || areaFilter);

  return (
    <section className="bg-white border border-slate-200/90 rounded-lg overflow-hidden shadow-[0_1px_2px_rgba(16,24,40,0.04)]">
      {/* Section Heading */}
      <div className="px-5 py-4 border-b border-slate-200/80 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <h3 className="text-sm font-semibold text-slate-900">Applications</h3>
          <span className="inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium bg-slate-100 text-slate-700 border border-slate-200/80 tabular-nums">
            {hasFilters
              ? `${applications.length} of ${totalCount ?? applications.length}`
              : `${applications.length} records`}
          </span>
        </div>
        <span className="text-xs text-slate-500">
          Select an application to inspect rule checks, AI draft, and record a decision
        </span>
      </div>

      {/* Search & Filters */}
      <div className="px-5 py-3 bg-slate-50/60 border-b border-slate-200/80 flex flex-wrap items-center gap-2.5">
        <div className="relative flex-1 min-w-[220px]">
          <svg
            className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="1.8"
          >
            <circle cx="11" cy="11" r="8" />
            <line x1="21" y1="21" x2="16.65" y2="16.65" />
          </svg>
          <input
            type="text"
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
            placeholder="Search by applicant name or ID..."
            className="w-full pl-9 pr-3 py-1.5 text-sm bg-white border border-slate-200 rounded-md focus:outline-none focus:ring-2 focus:ring-indigo-900/10 focus:border-indigo-400"
          />
        </div>

        <select
          value={statusFilter}
          onChange={(e) => onStatusChange(e.target.value)}
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-md bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-900/10 focus:border-indigo-400"
        >
          <option value="">All Statuses</option>
          <option value="pending">Pending Review</option>
          <option value="booked">Booked</option>
          <option value="needs_info">Needs Info</option>
          <option value="declined">Declined</option>
        </select>

        <select
          value={areaFilter}
          onChange={(e) => onAreaChange(e.target.value)}
          className="px-3 py-1.5 text-sm border border-slate-200 rounded-md bg-white text-slate-700 focus:outline-none focus:ring-2 focus:ring-indigo-900/10 focus:border-indigo-400"
        >
          <option value="">All Requested Areas</option>
          {areas.map((area) => (
            <option key={area} value={area}>
              {area}
            </option>
          ))}
        </select>

        {hasFilters && (
          <button
            type="button"
            onClick={onReset}
            className="px-3 py-1.5 text-xs font-medium text-slate-700 bg-white border border-slate-200 rounded-md hover:bg-slate-100 transition-colors"
          >
            Clear Filters
          </button>
        )}
      </div>

      {/* Table Body */}
      {loading ? (
        <div className="p-10 text-center text-sm text-slate-500">
          Loading applications...
        </div>
      ) : applications.length === 0 ? (
        <div className="p-10 text-center text-sm text-slate-500">
          No applications match the current filters.
        </div>
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-sm">
              <thead>
                <tr className="bg-[#F9FAFB] border-b border-slate-200 text-[11px] font-semibold text-slate-500 uppercase tracking-wider">
                  <th className="py-3 px-5">Application ID</th>
                  <th className="py-3 px-5">Applicant</th>
                  <th className="py-3 px-5">Requested Areas</th>
                  <th className="py-3 px-5">Submitted</th>
                  <th className="py-3 px-5">Review Status</th>
                  <th className="py-3 px-5 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {pageItems.map((app) => (
                  <tr
                    key={app.application_id}
                    className="hover:bg-slate-50/90 transition-colors"
                  >
                    <td className="py-3.5 px-5 font-semibold text-slate-900 whitespace-nowrap tabular-nums">
                      {app.application_id}
                    </td>
                    <td className="py-3.5 px-5 font-medium text-slate-800">
                      {app.applicant_name}
                    </td>
                    <td className="py-3.5 px-5">
                      <div className="flex flex-wrap gap-1.5">
                        {(app.requested_areas || []).map((area) => (
                          <span
                            key={area}
                            className="inline-block px-2 py-0.5 text-[11px] font-medium bg-slate-100 text-slate-700 rounded border border-slate-200/80"
                          >
                            {area}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3.5 px-5 text-slate-500 text-xs whitespace-nowrap tabular-nums">
                      {(app.submitted_at || "").slice(0, 16).replace("T", " ")}
                    </td>
                    <td className="py-3.5 px-5 whitespace-nowrap">
                      <StatusBadge status={app.status} />
                    </td>
                    <td className="py-3.5 px-5 text-right whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => onSelectApp(app.application_id)}
                        className="inline-flex items-center gap-1 px-3 py-1.5 text-xs font-medium text-white bg-[#1E293B] rounded-md hover:bg-indigo-950 transition-colors shadow-[0_1px_2px_rgba(16,24,40,0.06)]"
                      >
                        <span>Review</span>
                        <svg
                          className="w-3.5 h-3.5"
                          viewBox="0 0 24 24"
                          fill="none"
                          stroke="currentColor"
                          strokeWidth="2"
                        >
                          <polyline points="9 18 15 12 9 6" />
                        </svg>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Pagination */}
          <div className="px-5 py-3 bg-[#F9FAFB] border-t border-slate-200/80 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-600">
            <span>
              Showing{" "}
              <strong className="text-slate-900">
                {startIdx + 1}–{Math.min(startIdx + PAGE_SIZE, applications.length)}
              </strong>{" "}
              of <strong className="text-slate-900">{applications.length}</strong>{" "}
              applications
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={safePage <= 1}
                onClick={() => setPage((p) => Math.max(1, p - 1))}
                className="px-3 py-1.5 border border-slate-200 rounded-md bg-white text-slate-700 font-medium disabled:opacity-40 hover:bg-slate-50 transition-colors"
              >
                Previous
              </button>
              <span className="px-2 tabular-nums text-slate-500">
                Page {safePage} of {totalPages}
              </span>
              <button
                type="button"
                disabled={safePage >= totalPages}
                onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                className="px-3 py-1.5 border border-slate-200 rounded-md bg-white text-slate-700 font-medium disabled:opacity-40 hover:bg-slate-50 transition-colors"
              >
                Next
              </button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
