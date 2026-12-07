function StatIcon({ type }) {
  if (type === "total") {
    return (
      <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
        <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
        <polyline points="14 2 14 8 20 8" />
      </svg>
    );
  }
  if (type === "pending") {
    return (
      <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
        <circle cx="12" cy="12" r="9" />
        <polyline points="12 7 12 12 15 14" />
      </svg>
    );
  }
  if (type === "booked") {
    return (
      <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
        <path d="M22 11.08V12a10 10 0 1 1-5.93-9.14" />
        <polyline points="22 4 12 14.01 9 11.01" />
      </svg>
    );
  }
  if (type === "needs_info") {
    return (
      <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
        <circle cx="12" cy="12" r="9" />
        <line x1="12" y1="16" x2="12" y2="12" />
        <line x1="12" y1="8" x2="12.01" y2="8" />
      </svg>
    );
  }
  return (
    <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
      <circle cx="12" cy="12" r="9" />
      <line x1="15" y1="9" x2="9" y2="15" />
      <line x1="9" y1="9" x2="15" y2="15" />
    </svg>
  );
}

export default function DashboardStats({ counts }) {
  const cards = [
    {
      key: "total",
      label: "Total Applications",
      sublabel: "Valid current records",
      value: counts.total ?? 0,
      tone: "text-slate-900",
      iconBox: "bg-slate-100 text-slate-700",
    },
    {
      key: "pending",
      label: "Pending Review",
      sublabel: "Awaiting staff decision",
      value: counts.pending ?? 0,
      tone: "text-amber-700",
      iconBox: "bg-amber-50 text-amber-700",
    },
    {
      key: "booked",
      label: "Booked Inductions",
      sublabel: "Induction scheduled",
      value: counts.booked ?? 0,
      tone: "text-emerald-700",
      iconBox: "bg-emerald-50 text-emerald-700",
    },
    {
      key: "needs_info",
      label: "Awaiting Info",
      sublabel: "Follow-up requested",
      value: counts.needs_info ?? 0,
      tone: "text-indigo-700",
      iconBox: "bg-indigo-50 text-indigo-700",
    },
    {
      key: "declined",
      label: "Declined",
      sublabel: "Closed by staff",
      value: counts.declined ?? 0,
      tone: "text-rose-700",
      iconBox: "bg-rose-50 text-rose-700",
    },
  ];

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-3.5 mb-6">
      {cards.map((card) => (
        <div
          key={card.key}
          className="bg-white border border-slate-200/90 rounded-lg px-4 py-4 shadow-[0_1px_2px_rgba(16,24,40,0.04)]"
        >
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-slate-500">{card.label}</span>
            <span
              className={`w-7 h-7 rounded-md flex items-center justify-center ${card.iconBox}`}
            >
              <StatIcon type={card.key} />
            </span>
          </div>
          <div className={`text-2xl font-semibold tracking-tight mt-2 tabular-nums ${card.tone}`}>
            {card.value}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">{card.sublabel}</div>
        </div>
      ))}
    </div>
  );
}
