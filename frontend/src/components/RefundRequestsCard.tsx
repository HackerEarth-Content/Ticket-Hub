import { Fragment, useState } from "react";
import type { RefundOutcome, RefundRequest, RefundRequests } from "../types";
import { formatIstDateTime, formatRelativeTime, hubspotTicketUrl } from "../format";
import { StatTile, StatTileSkeleton } from "./StatTile";

interface Props {
  data: RefundRequests | null;
  loading: boolean;
}

type Filter = "all" | RefundOutcome;

// Icon + text + colour together, so the outcome never relies on colour alone.
const OUTCOME: Record<RefundOutcome, { label: string; icon: string; tone: string }> = {
  approved: { label: "Auto-approved", icon: "✓", tone: "good" },
  rejected: { label: "Sent back to Open", icon: "↩", tone: "warning" },
  error_retrying: { label: "Retrying", icon: "⟳", tone: "serious" },
  skipped: { label: "Skipped", icon: "–", tone: "neutral" },
};

function OutcomeChip({ r }: { r: RefundRequest }) {
  const o = OUTCOME[r.outcome];
  return (
    <span className={`chip ${o.tone}`}>
      <span aria-hidden="true">{o.icon}</span> {o.label}
      {r.dry_run && r.outcome !== "error_retrying" ? " (dry run)" : ""}
    </span>
  );
}

function Detail({ r }: { r: RefundRequest }) {
  return (
    <div className="refund-detail">
      <section>
        <h4>Rule checks</h4>
        {r.steps.length === 0 ? (
          <p className="card-sub">{r.reason ?? "No rules were evaluated."}</p>
        ) : (
          <ol className="refund-steps">
            {r.steps.map((s) => (
              <li key={s.step} className={s.passed ? "pass" : "fail"}>
                <span className="refund-step-mark" aria-label={s.passed ? "Passed" : "Failed"}>
                  {s.passed ? "✓" : "✗"}
                </span>
                <div>
                  <div className="refund-step-label">{s.label}</div>
                  <div className="card-sub">{s.detail}</div>
                </div>
              </li>
            ))}
          </ol>
        )}
        {r.outcome === "rejected" && r.reason && <p className="refund-reason">Exit reason: {r.reason}</p>}
        {r.last_error && <p className="refund-reason">Last error: {r.last_error}</p>}
      </section>

      <section>
        <h4>Billing details</h4>
        {r.billing ? (
          <dl className="refund-dl">
            <dt>Admin account</dt>
            <dd>{r.billing.account}</dd>
            <dt>Last billed amount</dt>
            <dd>${Number(r.billing.last_amount).toLocaleString("en-US", { minimumFractionDigits: 2 })}</dd>
            <dt>Invoice no.</dt>
            <dd>
              {r.billing.invoice_pdf ? (
                <a href={r.billing.invoice_pdf} target="_blank" rel="noopener noreferrer">
                  {r.billing.invoice_no}
                </a>
              ) : (
                r.billing.invoice_no
              )}
            </dd>
            <dt>Billing period</dt>
            <dd>{r.billing.billing_period}</dd>
            <dt>Admin email</dt>
            <dd>{r.admin_email ?? "—"}</dd>
          </dl>
        ) : (
          <p className="card-sub">No billing data{r.admin_email ? "" : " (no admin email on the ticket)"}.</p>
        )}
      </section>

      <section>
        <h4>Activity log</h4>
        <ul className="refund-log">
          {r.events.map((e, i) => (
            <li key={i}>
              <span className="refund-log-time">{formatIstDateTime(e.at)}</span>
              <span>
                <b>{e.event.replace(/_/g, " ")}</b>
                {e.detail ? ` — ${e.detail}` : ""}
              </span>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}

export function RefundRequestsCard({ data, loading }: Props) {
  const [filter, setFilter] = useState<Filter>("all");
  const [open, setOpen] = useState<string | null>(null);

  const s = data?.summary;
  const rows = (data?.requests ?? []).filter((r) => filter === "all" || r.outcome === filter);
  const chips: { key: Filter; label: string; n: number }[] = [
    { key: "all", label: "All", n: s?.total ?? 0 },
    { key: "approved", label: "Auto-approved", n: s?.approved ?? 0 },
    { key: "rejected", label: "Sent back to Open", n: s?.rejected ?? 0 },
    { key: "error_retrying", label: "Retrying", n: s?.retrying ?? 0 },
  ];

  return (
    <>
      <div className="stat-strip" style={{ gridTemplateColumns: "repeat(4, 1fr)", marginBottom: 14 }}>
        {loading || !s ? (
          [0, 1, 2, 3].map((i) => <StatTileSkeleton key={i} />)
        ) : (
          <>
            <StatTile label="Refund requests" value={s.total} foot="Entered Pending on Finance" />
            <StatTile label="Auto-approved" value={s.approved} tone="good" foot="All rules passed" />
            <StatTile label="Sent back to Open" value={s.rejected} tone="warn" foot="A rule failed" />
            <StatTile label="Retrying" value={s.retrying} tone={s.retrying ? "critical" : "default"} foot="Redash/HubSpot error" />
          </>
        )}
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <div className="card-title">Requests</div>
            <div className="card-sub">
              Tickets in Pending on Finance with refund request = Yes, newest first. Select a row for the rule checks and
              activity log.
              {data?.truncated ? " Showing the latest 500." : ""}
            </div>
          </div>
          <div className="refund-filters" role="group" aria-label="Filter by outcome">
            {chips.map((c) => (
              <button
                key={c.key}
                className={`refund-filter ${filter === c.key ? "active" : ""}`}
                aria-pressed={filter === c.key}
                onClick={() => setFilter(c.key)}
              >
                {c.label} <span className="num">{c.n}</span>
              </button>
            ))}
          </div>
        </div>

        {loading ? (
          <div className="skeleton" style={{ height: 180, width: "100%" }} />
        ) : rows.length === 0 ? (
          <div className="card-sub">No refund requests in this period.</div>
        ) : (
          <div className="tbl-wrap">
            <table>
              <thead>
                <tr>
                  <th aria-label="Expand" />
                  <th>Ticket</th>
                  <th>Account</th>
                  <th>Arrived in Finance</th>
                  <th>Outcome</th>
                  <th>Stopped at</th>
                  <th className="num">Last billed</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const isOpen = open === r.ticket_id;
                  return (
                    <Fragment key={r.ticket_id}>
                      <tr className={isOpen ? "refund-row open" : "refund-row"}>
                        <td>
                          <button
                            className="refund-expand"
                            aria-expanded={isOpen}
                            aria-label={`${isOpen ? "Hide" : "Show"} details for ticket ${r.ticket_id}`}
                            onClick={() => setOpen(isOpen ? null : r.ticket_id)}
                          >
                            {isOpen ? "▾" : "▸"}
                          </button>
                        </td>
                        <td className="name-cell" title={r.subject ?? undefined}>
                          <a href={hubspotTicketUrl(r.ticket_id)} target="_blank" rel="noopener noreferrer">
                            #{r.ticket_id}
                          </a>
                          <div className="card-sub">{r.subject ?? ""}</div>
                        </td>
                        <td>{r.billing?.account ?? r.account_name ?? "—"}</td>
                        <td>
                          {formatIstDateTime(r.entered_finance_at)}
                          <div className="card-sub">{formatRelativeTime(r.entered_finance_at)}</div>
                        </td>
                        <td>
                          <OutcomeChip r={r} />
                        </td>
                        <td>{r.outcome === "rejected" ? r.failed_step : "—"}</td>
                        <td className="num">
                          {r.billing ? `$${Number(r.billing.last_amount).toLocaleString("en-US")}` : "—"}
                        </td>
                      </tr>
                      {isOpen && (
                        <tr className="refund-detail-row">
                          <td colSpan={7}>
                            <Detail r={r} />
                          </td>
                        </tr>
                      )}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
