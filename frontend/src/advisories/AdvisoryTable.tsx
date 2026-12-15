import { Fragment, useState } from "react";
import { formatIstDateTime, formatRelativeTime } from "../format";
import { safeUrl, type Advisory, type AdvisoryStatus } from "./types";

const PRIORITY_TONE = { P0: "critical", P1: "serious" } as const;
const STATUS: Record<AdvisoryStatus, { label: string; icon: string; tone: string }> = {
  open: { label: "Open", icon: "●", tone: "warning" },
  acknowledged: { label: "Acknowledged", icon: "◐", tone: "neutral" },
  resolved: { label: "Resolved", icon: "✓", tone: "good" },
};

// Reasons that just restate a score already shown as a chip.
const RESTATES_SCORE = /^(CVSS|EPSS|In CISA KEV)/;

/** The actual signal behind the flag: scores when present, else the real reason (AI/vendor severity), else the source. */
function Signals({ a }: { a: Advisory }) {
  const reason = a.reason?.trim();
  const text = reason && !RESTATES_SCORE.test(reason) ? reason : !a.kev && a.cvss === null && a.epss === null ? (reason ?? `Reported by ${a.sources[0]?.name ?? "feed"}`) : null;
  return (
    <div className="adv-signals-wrap">
      <span className="adv-signals">
        {a.kev && <span className="chip critical">KEV</span>}
        {a.cvss !== null && <span className="num">CVSS {a.cvss}</span>}
        {a.epss !== null && <span className="num">EPSS {a.epss.toFixed(2)}</span>}
      </span>
      {text && <div className="card-sub adv-reason" title={text}>{text}</div>}
    </div>
  );
}

function Triage({ a, onUpdate }: { a: Advisory; onUpdate: (id: string, s: AdvisoryStatus, note: string) => Promise<void> }) {
  const [note, setNote] = useState(a.note ?? "");
  const [busy, setBusy] = useState<AdvisoryStatus | null>(null);
  const [err, setErr] = useState(false);

  async function act(status: AdvisoryStatus) {
    setBusy(status);
    setErr(false);
    try {
      await onUpdate(a.id, status, note);
    } catch {
      setErr(true);
    } finally {
      setBusy(null);
    }
  }

  const actions: [AdvisoryStatus, string][] =
    a.status === "open"
      ? [["acknowledged", "Acknowledge"], ["resolved", "Mark resolved"]]
      : a.status === "acknowledged"
        ? [["resolved", "Mark resolved"], ["open", "Reopen"]]
        : [["open", "Reopen"]];

  return (
    <div className="adv-triage">
      <label htmlFor={`adv-note-${a.id}`}>Action taken / note</label>
      <textarea id={`adv-note-${a.id}`} rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
      <div className="adv-actions">
        {actions.map(([s, label], i) => (
          <button key={s} className={i === 0 ? "adv-btn primary" : "adv-btn"} disabled={busy !== null} onClick={() => act(s)}>
            {busy === s ? "Saving…" : label}
          </button>
        ))}
        {err && <span className="adv-err" role="alert">Couldn't save. Try again.</span>}
      </div>
      {a.actioned_by && (
        <p className="card-sub">
          Last updated by {a.actioned_by} · {formatRelativeTime(a.actioned_at)}
        </p>
      )}
    </div>
  );
}

/** One-click acknowledge straight from the table row, so P1s never need expanding. */
function AckButton({ a, onUpdate }: { a: Advisory; onUpdate: Props["onUpdate"] }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(false);
  async function ack() {
    setBusy(true);
    setErr(false);
    try {
      await onUpdate(a.id, "acknowledged", a.note ?? ""); // keeps any note a P0 already has
    } catch {
      setErr(true);
      setBusy(false);
    }
  }
  return (
    <>
      <button className="adv-btn primary adv-ack" disabled={busy} onClick={ack} aria-label={`Acknowledge ${a.id}`}>
        {busy ? "Saving…" : "Acknowledge"}
      </button>
      {err && <span className="adv-err" role="alert">Couldn't save</span>}
    </>
  );
}

function Detail({ a, onUpdate }: { a: Advisory; onUpdate: (id: string, s: AdvisoryStatus, note: string) => Promise<void> }) {
  return (
    <div className={a.priority === "P0" ? "adv-detail" : "adv-detail p1"}>
      <section>
        <h4>Why it was flagged</h4>
        <p>{a.reason ?? "—"}</p>
        <p className="card-sub">
          {a.method === "ai" ? "Classified by the AI layer" : a.method === "rule" ? "Matched a severity rule" : "Source-tier fallback (AI unavailable)"}
          {a.slack_posted_at ? ` · Posted to Slack ${formatRelativeTime(a.slack_posted_at)}` : a.priority === "P0" ? " · Not posted to Slack" : ""}
        </p>
        {a.cve_ids.length > 0 && <p className="adv-cves">{a.cve_ids.join(", ")}</p>}
        {a.epss_percentile !== null && <p className="card-sub">EPSS percentile {(a.epss_percentile * 100).toFixed(0)}</p>}
      </section>
      <section>
        <h4>Reported by</h4>
        <ul className="adv-sources">
          {a.sources.map((s) => (
            <li key={s.source}>
              {safeUrl(s.url) ? (
                <a href={safeUrl(s.url)!} target="_blank" rel="noopener noreferrer">
                  {s.name}
                </a>
              ) : (
                s.name
              )}
            </li>
          ))}
        </ul>
        {a.sla_due_at && <p className="card-sub">Triage due {formatIstDateTime(a.sla_due_at)}</p>}
      </section>
      {a.priority === "P0" && (
        <section>
          <h4>Triage</h4>
          <Triage a={a} onUpdate={onUpdate} />
        </section>
      )}
    </div>
  );
}

interface Props {
  rows: Advisory[];
  onUpdate: (id: string, s: AdvisoryStatus, note: string) => Promise<void>;
}

export function AdvisoryTable({ rows, onUpdate }: Props) {
  const [open, setOpen] = useState<string | null>(null);
  return (
    <div className="tbl-wrap">
      <table>
        <thead>
          <tr>
            <th aria-label="Expand" />
            <th>Priority</th>
            <th>Advisory</th>
            <th>Signals</th>
            <th>Flagged</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((a) => {
            const isOpen = open === a.id;
            const st = STATUS[a.status];
            return (
              <Fragment key={a.id}>
                <tr className={isOpen ? "adv-row open" : "adv-row"}>
                  <td>
                    <button
                      className="adv-expand"
                      aria-expanded={isOpen}
                      aria-label={`${isOpen ? "Hide" : "Show"} details for ${a.id}`}
                      onClick={() => setOpen(isOpen ? null : a.id)}
                    >
                      {isOpen ? "▾" : "▸"}
                    </button>
                  </td>
                  <td>
                    <span className={`chip ${PRIORITY_TONE[a.priority]}`}>{a.priority}</span>
                  </td>
                  <td className="name-cell" title={a.title}>
                    {safeUrl(a.url) ? (
                      <a href={safeUrl(a.url)!} target="_blank" rel="noopener noreferrer">
                        {a.title}
                      </a>
                    ) : (
                      a.title
                    )}
                    {a.affected_tools.length > 0 && <span className="chip critical" title="Mentions a tool in the IT registry">Affects {a.affected_tools.join(", ")}</span>}
                    <div className="card-sub">{a.sources.map((s) => s.name).join(" · ")}</div>
                  </td>
                  <td>
                    <Signals a={a} />
                  </td>
                  <td>
                    {formatIstDateTime(a.first_flagged_at)}
                    <div className="card-sub">{formatRelativeTime(a.first_flagged_at)}</div>
                  </td>
                  <td>
                    {a.status === "open" ? (
                      <AckButton a={a} onUpdate={onUpdate} />
                    ) : (
                      <span className={`chip ${st.tone}`} title={a.actioned_by ? `${st.label} by ${a.actioned_by}` : undefined}>
                        <span aria-hidden="true">{st.icon}</span> {st.label}
                      </span>
                    )}
                    {a.overdue && <span className="chip critical adv-overdue">Overdue</span>}
                  </td>
                </tr>
                {isOpen && (
                  <tr className="adv-detail-row">
                    <td colSpan={6}>
                      <Detail a={a} onUpdate={onUpdate} />
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
