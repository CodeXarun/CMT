import { getExportCsvUrl } from "../services/api.js";

function DashboardIcon() {
  return (
    <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <rect x="3" y="3" width="7" height="7" rx="1.5" />
      <rect x="14" y="3" width="7" height="7" rx="1.5" />
      <rect x="3" y="14" width="7" height="7" rx="1.5" />
      <rect x="14" y="14" width="7" height="7" rx="1.5" />
    </svg>
  );
}

function ApplicationsIcon() {
  return (
    <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M9 5H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2h-2" />
      <rect x="9" y="3" width="6" height="4" rx="1" />
      <path d="M9 12h6M9 16h4" />
    </svg>
  );
}

function DownloadIcon() {
  return (
    <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4" />
      <polyline points="7 10 12 15 17 10" />
      <line x1="12" y1="15" x2="12" y2="3" />
    </svg>
  );
}

export default function Sidebar({ onSelectOverview, hasSelectedApp }) {
  return (
    <aside className="w-full md:w-64 bg-white border-b md:border-b-0 md:border-r border-slate-200/90 px-4 py-5 flex flex-col justify-between shrink-0">
      <div>
        {/* Brand Header */}
        <div className="flex items-center gap-2.5 px-2 mb-7">
          <div className="w-8 h-8 rounded-lg bg-[#1E293B] text-white flex items-center justify-center shadow-sm">
            <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M12 2L2 7l10 5 10-5-10-5z" />
              <path d="M2 17l10 5 10-5" />
              <path d="M2 12l10 5 10-5" />
            </svg>
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight text-slate-900 leading-none">
              CMTPL
            </div>
            <div className="text-[11px] font-medium text-slate-500 mt-1 leading-none">
              Operations Console
            </div>
          </div>
        </div>

        {/* Primary Navigation */}
        <div className="px-2 mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Workspace
        </div>
        <nav className="flex md:flex-col gap-1">
          <button
            type="button"
            onClick={onSelectOverview}
            className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-sm font-medium transition-colors ${
              !hasSelectedApp
                ? "bg-indigo-50/80 text-indigo-950 border border-indigo-100"
                : "text-slate-600 hover:bg-slate-50 hover:text-slate-900 border border-transparent"
            }`}
          >
            <DashboardIcon />
            <span>Dashboard</span>
          </button>

          <button
            type="button"
            onClick={onSelectOverview}
            className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-sm font-medium transition-colors ${
              hasSelectedApp
                ? "bg-indigo-50/80 text-indigo-950 border border-indigo-100"
                : "text-slate-600 hover:bg-slate-50 hover:text-slate-900 border border-transparent"
            }`}
          >
            <ApplicationsIcon />
            <span>Applications</span>
          </button>
        </nav>

        {/* Actions */}
        <div className="px-2 mt-6 mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Exports
        </div>
        <a
          href={getExportCsvUrl()}
          className="w-full flex items-center gap-2.5 px-3 py-2 rounded-md text-sm font-medium text-slate-700 bg-white border border-slate-200/90 hover:bg-slate-50 hover:border-slate-300 transition-colors shadow-[0_1px_2px_rgba(16,24,40,0.03)]"
        >
          <DownloadIcon />
          <span>Export decisions.csv</span>
        </a>
      </div>

      {/* Staff Profile */}
      <div className="hidden md:block pt-4 mt-6 border-t border-slate-200/80">
        <div className="flex items-center gap-2.5 px-2 py-1.5 rounded-md">
          <div className="w-8 h-8 rounded-full bg-slate-900 text-white text-xs font-semibold flex items-center justify-center shrink-0">
            SR
          </div>
          <div className="min-w-0">
            <div className="text-xs font-semibold text-slate-900 truncate">
              Staff Reviewer
            </div>
            <div className="text-[11px] text-slate-500 truncate">
              Human-in-the-loop
            </div>
          </div>
        </div>
      </div>
    </aside>
  );
}
