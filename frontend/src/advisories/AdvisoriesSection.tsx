import { useMemo, useState } from "react";
import { StatTile, StatTileSkeleton } from "../components/StatTile";
import type { Period } from "../types";
import { AdvisoryTable } from "./AdvisoryTable";
import { FeedHealth } from "./FeedHealth";
import { useAdvisories } from "./useAdvisories";
import "./advisories.css";

type Filter = "focus" | "overdue" | "P0" | "P1" | "all";

// P1 is informational, so the default view only surfaces the P1s most likely to matter.
const P1_FOCUS = 10;

interface Props {
  period: Period;
  refreshKey: number;
}

/** The whole "Security advisories" tab. Owns its data hook and styles so App.tsx only mounts it. */
export default function AdvisoriesSection({ period, refreshKey }: Props) {
  const { data, loading, error, update } = useAdvisories(period, true, refreshKey);
  const [filter, setFilter] = useState<Filter>("focus");

  const s = data?.summary;
  const rows = useMemo(() => {
    const all = data?.advisories ?? [];
    if (filter === "focus") {
      let p1 = 0;
      return all.filter((a) => {
        if (a.status === "resolved") return false;
        if (a.priority === "P0") return a.status === "open";
        return a.status === "open" && p1++ < P1_FOCUS; // server already ranks P1 by KEV/EPSS/CVSS
      });
    }
    return all.filter((a) => filter === "all" || (filter === "overdue" ? a.overdue : a.priority === filter));
  }, [data, filter]);
  const hiddenP1 = filter === "focus" ? Math.max(0, (data?.advisories ?? []).filter((a) => a.priority === "P1" && a.status === "open").length - P1_FOCUS) : 0;
  const chips: { key: Filter; label: string; n: number }[] = [
    { key: "focus", label: "Needs attention", n: (s?.open ?? 0) + Math.min(P1_FOCUS, s?.p1 ?? 0) },
    { key: "overdue", label: "Overdue", n: s?.overdue ?? 0 },
    { key: "P0", label: "All P0", n: s?.p0 ?? 0 },
    { key: "P1", label: "All P1", n: s?.p1 ?? 0 },
    { key: "all", label: "Everything", n: s?.total ?? 0 },
  ];

  return (
    <>
      <div className="stat-strip" style={{ gridTemplateColumns: "repeat(4, 1fr)", marginBottom: 14 }}>
        {!s ? (
          loading ? [0, 1, 2, 3].map((i) => <StatTileSkeleton key={i} />) : null
        ) : (
          <>
            <StatTile label="Needs action" value={s.open} tone={s.open ? "critical" : "good"} foot="P0 awaiting acknowledgement" />
            <StatTile label="Overdue" value={s.overdue} tone={s.overdue ? "critical" : "good"} foot="P0 past its 4h triage SLA" />
            <StatTile label="Worth a look" value={s.p1_recent} foot="New P1 in 24h · no action required" />
            <StatTile label="In CISA KEV" value={s.kev} tone={s.kev ? "warn" : "default"} foot="Exploited in the wild" />
          </>
        )}
      </div>

      <FeedHealth feeds={data?.feeds ?? []} loading={loading} />

      <div className="card">
        <div className="card-head">
          <div>
            <div className="card-title">Flagged advisories</div>
            <div className="card-sub">
              P0 is the action queue. P1 is informational: ranked by exploit likelihood, no acknowledgement needed, and hidden after 7 days. Select a row for details.
              {data?.truncated ? " Showing the latest 500." : ""}
            </div>
          </div>
          <div className="adv-filters" role="group" aria-label="Filter advisories">
            {chips.map((c) => (
              <button key={c.key} className={`adv-filter ${filter === c.key ? "active" : ""}`} aria-pressed={filter === c.key} onClick={() => setFilter(c.key)}>
                {c.label} <span className="num">{c.n}</span>
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div className="skeleton" style={{ height: 180, width: "100%" }} />
        ) : error && !data ? (
          <div className="card-sub" role="alert">Couldn't load advisories.</div>
        ) : rows.length === 0 ? (
          <div className="card-sub">{filter === "focus" ? "Nothing needs action right now." : "No advisories match."}</div>
        ) : (
          <AdvisoryTable rows={rows} onUpdate={update} />
        )}
        {hiddenP1 > 0 && (
          <p className="card-sub" style={{ marginTop: 10 }}>
            Showing the {P1_FOCUS} most likely-to-matter P1s. {hiddenP1} more under <b>All P1</b>.
          </p>
        )}
      </div>
    </>
  );
}
