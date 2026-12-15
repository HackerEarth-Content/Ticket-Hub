import { Fragment, useMemo, useState } from "react";
import { StatTile, StatTileSkeleton } from "../components/StatTile";
import { ActivityLog } from "./ActivityLog";
import { Avatar } from "./Avatar";
import { ToolDetail } from "./ToolDetail";
import { ToolForm } from "./ToolForm";
import type { ItTool, ToolAlert } from "./types";
import { daysLeft, fmtDate } from "./util";
import { useItTools } from "./useItTools";
import "./itTools.css";

type Filter = "all" | "alerts" | "licensed" | "unowned";
const TONE = { critical: "critical", warn: "warning", info: "neutral" } as const;
const worst = (t: ItTool) => (t.alerts.some((a) => a.level === "critical") ? "critical" : t.alerts.some((a) => a.level === "warn") ? "warn" : "ok");

function Owner({ t }: { t: ItTool }) {
  return t.owner ? (
    <span className="it-person">
      <Avatar name={t.owner} />
      {t.owner}
    </span>
  ) : (
    <span className="chip neutral">Unassigned</span>
  );
}

function Admins({ t }: { t: ItTool }) {
  if (!t.admins.length) return <span className="it-none">None recorded</span>;
  const shown = t.admins.slice(0, 3);
  return (
    <span className="it-stack" title={t.admins.map((a) => a.name).join(", ")}>
      {shown.map((a) => (
        <Avatar key={a.id} name={a.name} />
      ))}
      {t.admins.length > 3 && <span className="it-more">+{t.admins.length - 3}</span>}
      <span className="it-sr">{t.admins.map((a) => a.name).join(", ")}</span>
    </span>
  );
}

function Seats({ t }: { t: ItTool }) {
  if (t.licenses_total === null) return <span className="it-none">—</span>;
  const used = t.licenses_used ?? 0;
  const cap = t.alerts.find((a) => a.key === "capacity");
  const pct = t.licenses_total ? Math.min(100, Math.round((used / t.licenses_total) * 100)) : 0;
  if (t.licenses_total < 6) return <span className="it-seat-n">{used} of {t.licenses_total}</span>;
  return (
    <div className="it-seats" title={cap?.message}>
      <div className={`it-meter ${cap?.level ?? ""}`} role="img" aria-label={`${used} of ${t.licenses_total} seats used`}>
        <span style={{ width: `${pct}%` }} />
      </div>
      <span className="it-seat-n">{used} of {t.licenses_total}</span>
    </div>
  );
}

function Renewal({ t }: { t: ItTool }) {
  if (!t.license_expiry) return <span className="it-none">{t.license_term === "Unlimited" ? "No expiry" : "—"}</span>;
  const d = daysLeft(t.license_expiry);
  const exp = t.alerts.find((a) => a.key === "expiry");
  return (
    <div>
      {exp ? <span className={`chip ${TONE[exp.level]}`}>{d < 0 ? "Expired" : `${d} day${d === 1 ? "" : "s"} left`}</span> : <span className="it-date">{fmtDate(t.license_expiry)}</span>}
      {exp && <div className="it-date">{fmtDate(t.license_expiry)}</div>}
    </div>
  );
}

/** The whole "IT tools" tab: the Access Control Matrix, kept live, with license and seat alerts. */
export default function ItToolsSection({ refreshKey }: { refreshKey: number }) {
  const { data, loading, error, rev, saveTool, removeTool, saveAdmin, removeAdmin } = useItTools(refreshKey);
  const [filter, setFilter] = useState<Filter>("all");
  const [dept, setDept] = useState("");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const [logOpen, setLogOpen] = useState(false);
  const [form, setForm] = useState<ItTool | "new" | null>(null);

  const s = data?.summary;
  const depts = useMemo(() => [...new Set((data?.tools ?? []).map((t) => t.department ?? "Unassigned"))].sort(), [data]);
  const groups = useMemo(() => {
    const needle = q.trim().toLowerCase();
    const m = new Map<string, ItTool[]>();
    for (const t of data?.tools ?? []) {
      const d = t.department ?? "Unassigned";
      const hit = !needle || [t.name, t.department, t.owner, ...t.admins.map((a) => a.name)].some((x) => x?.toLowerCase().includes(needle));
      const f =
        filter === "all" ||
        (filter === "alerts" ? t.alerts.some((a) => a.level !== "info") : filter === "licensed" ? t.licenses_total !== null || t.license_expiry !== null : !t.owner);
      if (hit && f && (!dept || d === dept)) m.set(d, [...(m.get(d) ?? []), t]);
    }
    return [...m.entries()].sort(([a], [b]) => (a === "Unassigned" ? 1 : b === "Unassigned" ? -1 : a.localeCompare(b)));
  }, [data, filter, dept, q]);
  const count = groups.reduce((n, [, r]) => n + r.length, 0);
  const attention = useMemo(
    () =>
      (data?.tools ?? [])
        .flatMap((t) => t.alerts.filter((a) => a.level !== "info").map((a) => ({ t, a })))
        .sort((x, y) => Number(y.a.level === "critical") - Number(x.a.level === "critical")),
    [data],
  );
  const chips: [Filter, string][] = [["all", "All"], ["alerts", "With alerts"], ["licensed", "Licensed"], ["unowned", "No owner"]];
  const label = (a: ToolAlert) => (a.level === "critical" ? "Act now" : "Plan ahead");

  return (
    <>
      <div className="stat-strip" style={{ gridTemplateColumns: "repeat(4, 1fr)", marginBottom: 14 }}>
        {!s ? (
          loading ? [0, 1, 2, 3].map((i) => <StatTileSkeleton key={i} />) : null
        ) : (
          <>
            <StatTile label="Tools tracked" value={s.total} foot={`${depts.length} departments`} />
            <StatTile label="Act now" value={s.critical} tone={s.critical ? "critical" : "good"} foot="Expired license or no free seats" />
            <StatTile label="Licenses ending soon" value={s.expiring} tone={s.expiring ? "warn" : "good"} foot="Within 60 days" />
            <StatTile label="Without an owner" value={s.unowned} tone={s.unowned ? "warn" : "good"} foot="No one accountable yet" />
          </>
        )}
      </div>

      {attention.length > 0 && (
        <section className="it-attention" aria-label="Needs attention">
          {attention.map(({ t, a }) => (
            <article key={`${t.id}-${a.key}`} className={`it-alert ${a.level}`}>
              <div>
                <span className={`chip ${TONE[a.level]}`}>{label(a)}</span>
                <h3>{t.name}</h3>
                <p>{a.message}</p>
                <p className="it-note">{t.owner ? `Owner: ${t.owner}` : "No owner assigned"}</p>
              </div>
              <button className="it-btn" onClick={() => setForm(t)} aria-label={`Update license for ${t.name}`}>Update</button>
            </article>
          ))}
        </section>
      )}

      <div className="card it-card">
        <div className="card-head">
          <div>
            <div className="card-title">Tools and access</div>
            <div className="card-sub">Who owns and administers each tool, and what's licensed. Edits save straight away, and license and seat alerts go to Slack.</div>
          </div>
          <button className="it-btn primary" onClick={() => setForm("new")}>Add tool</button>
        </div>

        <div className="it-toolbar">
          <input type="search" aria-label="Search tools" placeholder="Search by tool, owner or administrator" value={q} onChange={(e) => setQ(e.target.value)} />
          <select aria-label="Department" value={dept} onChange={(e) => setDept(e.target.value)}>
            <option value="">All departments</option>
            {depts.map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
          <div className="it-chips" role="group" aria-label="Filter tools">
            {chips.map(([k, l]) => (
              <button key={k} className={`it-filter ${filter === k ? "active" : ""}`} aria-pressed={filter === k} onClick={() => setFilter(k)}>
                {l}
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div className="skeleton" style={{ height: 220, width: "100%" }} />
        ) : error && !data ? (
          <p className="it-empty" role="alert">Couldn't load tools. Check the connection and refresh.</p>
        ) : count === 0 ? (
          <p className="it-empty">No tools match. Clear the search or filters to see everything.</p>
        ) : (
          <div className="it-wrap" role="region" aria-label="Tools and access table" tabIndex={0}>
            <table className="it-table">
              <thead>
                <tr>
                  <th aria-label="Expand" />
                  <th>Tool</th>
                  <th>Owner</th>
                  <th>Administrators</th>
                  <th>Seats</th>
                  <th>License</th>
                </tr>
              </thead>
              <tbody>
                {groups.map(([d, rows]) => (
                  <Fragment key={d}>
                    <tr className="it-group">
                      <th colSpan={6} scope="colgroup">
                        {d} <span>{rows.length}</span>
                      </th>
                    </tr>
                    {rows.map((t) => {
                      const isOpen = open === t.id;
                      return (
                        <Fragment key={t.id}>
                          <tr className={`it-row ${worst(t)} ${isOpen ? "open" : ""}`}>
                            <td>
                              <button className="it-expand" aria-expanded={isOpen} aria-label={`${isOpen ? "Hide" : "Show"} details for ${t.name}`} onClick={() => setOpen(isOpen ? null : t.id)}>
                                <span aria-hidden="true">{isOpen ? "▾" : "▸"}</span>
                              </button>
                            </td>
                            <td className="it-tool">
                              <b>{t.name}</b>
                              {t.description && <span>{t.description}</span>}
                            </td>
                            <td><Owner t={t} /></td>
                            <td><Admins t={t} /></td>
                            <td><Seats t={t} /></td>
                            <td><Renewal t={t} /></td>
                          </tr>
                          {isOpen && (
                            <tr className="it-detail-row">
                              <td colSpan={6}>
                                <ToolDetail
                                  tool={t}
                                  rev={rev}
                                  onEdit={() => setForm(t)}
                                  onDelete={async () => {
                                    await removeTool(t.id);
                                    setOpen(null);
                                  }}
                                  saveAdmin={(id, a) => saveAdmin(t.id, id, a)}
                                  removeAdmin={removeAdmin}
                                />
                              </td>
                            </tr>
                          )}
                        </Fragment>
                      );
                    })}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <details className="card it-activity" onToggle={(e) => setLogOpen(e.currentTarget.open)}>
        <summary>
          <span className="card-title">Activity log</span>
          <span className="card-sub">Every change to a tool or its administrators, and who made it</span>
        </summary>
        {logOpen && <ActivityLog kind="tool" limit={50} rev={rev} />}
      </details>

      {form && (
        <ToolForm
          key={form === "new" ? "new" : form.id}
          tool={form === "new" ? null : form}
          onSave={async (t, admin) => {
            await saveTool(form === "new" ? null : form.id, t, admin);
            setForm(null);
          }}
          onCancel={() => setForm(null)}
        />
      )}
    </>
  );
}
