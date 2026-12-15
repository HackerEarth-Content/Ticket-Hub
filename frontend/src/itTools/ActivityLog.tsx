import { useEffect, useState } from "react";
import { api } from "../api";
import { formatIstDateTime, formatRelativeTime } from "../format";
import type { AuditEvent } from "./types";

const label = (k: string) => k.replace(/_/g, " ");
const val = (v: unknown) => {
  const s = v === null || v === undefined || v === "" ? "empty" : Array.isArray(v) ? v.join(", ") || "empty" : String(v);
  return s.length > 60 ? `${s.slice(0, 57)}…` : s;
};

function summary(e: AuditEvent): string {
  const subject = e.entity === "tool_admin" ? `administrator ${e.name}` : e.entity === "tool" ? `${e.name}` : e.name;
  switch (e.action) {
    case "create": return e.entity === "tool" ? `Added tool ${subject}` : `Added ${subject}`;
    case "delete": return e.entity === "tool" ? `Deleted tool ${subject}` : `Removed ${subject}`;
    case "update": return `Changed ${subject}`;
    case "alert_sent": return `Slack alert sent for ${subject}`;
    case "acknowledge": return `Acknowledged ${subject}`;
    case "resolve": return `Resolved ${subject}`;
    case "reopen": return `Reopened ${subject}`;
    default: return `${e.action} ${subject}`;
  }
}

function Details({ e }: { e: AuditEvent }) {
  if (e.action === "update" || e.entity === "tool_admin" || e.action === "acknowledge" || e.action === "resolve" || e.action === "reopen") {
    const rows = Object.entries(e.changes);
    return (
      <>
        {rows.map(([k, [a, b]]) => (
          <div key={k} className="it-change">
            <span>{label(k)}</span> {val(a)} <span aria-hidden="true">→</span><span className="it-sr"> to </span> {val(b)}
          </div>
        ))}
        {e.note && e.action !== "update" && <div className="it-change">{e.note}</div>}
      </>
    );
  }
  return e.note ? <div className="it-change">{e.note}</div> : null;
}

/** Newest-first change history. `scope` narrows it to one tool; refetches whenever `rev` changes. */
export function ActivityLog({ kind, scope, limit, rev, compact }: { kind: "tool" | "advisory"; scope?: string; limit: number; rev: number; compact?: boolean }) {
  const [events, setEvents] = useState<AuditEvent[] | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let live = true;
    api.audit(kind, scope, limit).then(
      (r) => live && (setEvents(r), setError(false)),
      () => live && setError(true),
    );
    return () => {
      live = false;
    };
  }, [kind, scope, limit, rev]);

  if (error && !events) return <p className="it-note" role="alert">Couldn't load the history.</p>;
  if (!events) return <div className="skeleton" style={{ height: compact ? 40 : 90, width: "100%" }} />;
  if (!events.length) return <p className="it-note">Nothing recorded yet. Changes made from here show up in this list.</p>;
  return (
    <ol className={compact ? "it-log compact" : "it-log"}>
      {events.map((e) => (
        <li key={e.id}>
          <div className="it-log-head">
            <b>{summary(e)}</b>
            <time dateTime={e.at} title={formatIstDateTime(e.at)}>{formatRelativeTime(e.at)}</time>
          </div>
          <div className="it-log-by">by {e.actor}</div>
          <Details e={e} />
        </li>
      ))}
    </ol>
  );
}
