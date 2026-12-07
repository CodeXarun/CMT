import { useCallback, useEffect, useState } from "react";
import ApplicationDetails from "../components/ApplicationDetails.jsx";
import ApplicationTable from "../components/ApplicationTable.jsx";
import DashboardStats from "../components/DashboardStats.jsx";
import Sidebar from "../components/Sidebar.jsx";
import {
  fetchApplicationDetail,
  fetchApplications,
  submitDecision,
} from "../services/api.js";

export default function Dashboard() {
  const [counts, setCounts] = useState({
    total: 0,
    pending: 0,
    booked: 0,
    needs_info: 0,
    declined: 0,
  });
  const [areas, setAreas] = useState([]);
  const [applications, setApplications] = useState([]);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [areaFilter, setAreaFilter] = useState("");
  const [loadingList, setLoadingList] = useState(true);

  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [submitting, setSubmitting] = useState(false);

  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  const loadList = useCallback(async () => {
    setLoadingList(true);
    setError("");
    try {
      const data = await fetchApplications({
        q: query,
        status: statusFilter,
        area: areaFilter,
      });
      setCounts(data.counts);
      setAreas(data.areas || []);
      setApplications(data.applications || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingList(false);
    }
  }, [query, statusFilter, areaFilter]);

  useEffect(() => {
    loadList();
  }, [loadList]);

  async function handleSelectApp(appId) {
    setSelectedId(appId);
    setLoadingDetail(true);
    setMessage("");
    setError("");
    try {
      const data = await fetchApplicationDetail(appId);
      setDetail(data);
    } catch (err) {
      setError(err.message);
      setDetail(null);
    } finally {
      setLoadingDetail(false);
    }
  }

  async function handleSubmitDecision(payload) {
    setSubmitting(true);
    setMessage("");
    setError("");
    try {
      await submitDecision(payload);
      setMessage(`Decision '${payload.decision}' saved for ${payload.application_id}.`);
      const updatedDetail = await fetchApplicationDetail(payload.application_id);
      setDetail(updatedDetail);
      await loadList();
      return true;
    } catch (err) {
      setError(err.message);
      return false;
    } finally {
      setSubmitting(false);
    }
  }

  function handleBackToOverview() {
    setSelectedId(null);
    setDetail(null);
    setMessage("");
    setError("");
    loadList();
  }

  return (
    <div className="min-h-screen flex flex-col md:flex-row bg-[#F7F8FA] text-slate-900">
      <Sidebar
        onSelectOverview={handleBackToOverview}
        hasSelectedApp={Boolean(selectedId)}
      />

      <main className="flex-1 min-w-0 flex flex-col">
        <header className="bg-white border-b border-slate-200/90 px-6 py-3.5 flex items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold tracking-tight text-slate-900">
              {selectedId ? `Application ${selectedId}` : "Application Review Queue"}
            </h2>
            <p className="text-xs text-slate-500 mt-0.5">
              {selectedId
                ? "Inspect applicant profile, deterministic rule checks, AI draft, and record staff decision"
                : "Review workshop applications, inspect Python rule checks, and manage induction decisions"}
            </p>
          </div>

          <div className="flex items-center gap-3 shrink-0">
            <span className="hidden sm:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-slate-100 text-slate-700 border border-slate-200/80">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-500" />
              SQLite Active
            </span>
            <div className="flex items-center gap-2 pl-3 border-l border-slate-200/80">
              <div className="w-7 h-7 rounded-full bg-[#1E293B] text-white text-[11px] font-semibold flex items-center justify-center">
                SR
              </div>
              <span className="hidden sm:inline text-xs font-medium text-slate-700">
                Staff Reviewer
              </span>
            </div>
          </div>
        </header>

        <div className="w-full max-w-[1140px] mx-auto px-4 sm:px-8 py-8">
          {error && (
            <div className="mb-6 px-4 py-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-sm">
              {error}
            </div>
          )}
          {message && (
            <div className="mb-6 px-4 py-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-sm">
              {message}
            </div>
          )}

          {!selectedId && <DashboardStats counts={counts} />}

          {selectedId ? (
            <ApplicationDetails
              detail={detail}
              loading={loadingDetail}
              submitting={submitting}
              onBack={handleBackToOverview}
              onSubmitDecision={handleSubmitDecision}
            />
          ) : (
            <ApplicationTable
              applications={applications}
              totalCount={counts.total}
              areas={areas}
              query={query}
              statusFilter={statusFilter}
              areaFilter={areaFilter}
              loading={loadingList}
              onQueryChange={setQuery}
              onStatusChange={setStatusFilter}
              onAreaChange={setAreaFilter}
              onReset={() => {
                setQuery("");
                setStatusFilter("");
                setAreaFilter("");
              }}
              onSelectApp={handleSelectApp}
            />
          )}
        </div>
      </main>
    </div>
  );
}
