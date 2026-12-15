import { useId, useMemo, useState, type FormEvent } from "react";
import { ROLE_LABEL, canInfosec, canSupport } from "../access";
import { formatIstDateTime, formatRelativeTime } from "../format";
import { Avatar } from "../itTools/Avatar";
import type { AuditEvent } from "../itTools/types";
import type { AccessMember, CurrentUser, Role } from "../types";
import { useAccess } from "./useAccess";
import "../itTools/itTools.css"; // Avatar and .it-btn live here
import "./profile.css";

const ROLES: Role[] = ["super_admin", "support", "infosec"];
const ABOUT: Record<Role, { who: string; sees: string }> = {
  super_admin: { who: "Full access", sees: "Everything, and can add, remove and re-assign people here." },
  support: { who: "Support team", sees: "Support dashboards, refund requests and frontline agents." },
  infosec: { who: "InfoSec team", sees: "Security advisories and the IT tools registry." },
};
const isEmail = (v: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v.trim());
const display = (m: AccessMember) => m.name ?? m.email.split("@")[0];

interface Props {
  user: CurrentUser;
  onLogout: () => void;
  onExport: () => void;
  exporting: boolean;
}

export default function ProfilePage({ user, onLogout, onExport, exporting }: Props) {
  const role = user.role;
  return (
    <div className="pf">
      <section className="card pf-me" aria-label="Your profile">
        <Avatar name={user.name ?? user.email} size={56} />
        <div className="pf-me-text">
          <h2 className="pf-name">{user.name ?? user.email}</h2>
          <div className="pf-email">{user.email}</div>
          <div className="pf-me-role">
            {role ? <span className={`pf-role ${role}`}>{ROLE_LABEL[role]}</span> : <span className="chip neutral">No access</span>}
            <span className="pf-sees">{role ? ABOUT[role].sees : "A super admin removed your access. Ask one to add you back."}</span>
          </div>
        </div>
        <div className="pf-me-actions">
          {canSupport(role) && (
            <button className="it-btn" onClick={onExport} disabled={exporting}>
              {exporting ? "Exporting…" : "Export this period"}
            </button>
          )}
          <button className="it-btn" onClick={onLogout}>
            Sign out
          </button>
        </div>
      </section>

      {role === "super_admin" ? (
        <AccessManager me={user.email} />
      ) : (
        <p className="pf-note">
          {canInfosec(role) ? "You can open Security advisories and IT tools." : canSupport(role) ? "You can open the support dashboards." : ""} Access is managed by the super admins; ask one of them
          if you need a different role.
        </p>
      )}
    </div>
  );
}

function AccessManager({ me }: { me: string }) {
  const { members, log, error, add, setRole, remove } = useAccess();
  const byRole = useMemo(() => {
    const g: Record<Role, AccessMember[]> = { super_admin: [], support: [], infosec: [] };
    (members ?? []).forEach((m) => g[m.role].push(m));
    return g;
  }, [members]);

  if (error) return <div className="error-banner">{error}</div>;
  if (!members) return <div className="skeleton" style={{ height: 260, width: "100%" }} />;

  return (
    <>
      <div className="pf-cols">
        {ROLES.map((r) => (
          <RoleColumn key={r} role={r} members={byRole[r]} me={me} onAdd={add} onSetRole={setRole} onRemove={remove} />
        ))}
      </div>
      <details className="card pf-log">
        <summary>
          <span className="card-title">Recent access changes</span>
        </summary>
        {log.length === 0 ? <p className="pf-empty">Nothing yet.</p> : <ul>{log.map((e) => <li key={e.id}>{describe(e)}<time dateTime={e.at} title={formatIstDateTime(e.at)}>{formatRelativeTime(e.at)}</time></li>)}</ul>}
      </details>
    </>
  );
}

function describe(e: AuditEvent): string {
  const [from, to] = (e.changes.role as [Role | null, Role | null] | undefined) ?? [null, null];
  const who = e.actor.split("@")[0];
  if (e.action === "create") return `${who} added ${e.name} as ${ROLE_LABEL[to as Role] ?? to}`;
  if (e.action === "delete") return `${who} removed ${e.name} (was ${ROLE_LABEL[from as Role] ?? from})`;
  return `${who} changed ${e.name} from ${ROLE_LABEL[from as Role] ?? from} to ${ROLE_LABEL[to as Role] ?? to}`;
}

interface ColProps {
  role: Role;
  members: AccessMember[];
  me: string;
  onAdd: (email: string, role: Role) => Promise<string | null>;
  onSetRole: (email: string, role: Role) => Promise<string | null>;
  onRemove: (email: string) => Promise<string | null>;
}

function RoleColumn({ role, members, me, onAdd, onSetRole, onRemove }: ColProps) {
  const id = useId();
  const [email, setEmail] = useState("");
  const [touched, setTouched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const invalid = touched && !isEmail(email);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setTouched(true);
    if (!isEmail(email)) return;
    setBusy(true);
    const msg = await onAdd(email.trim().toLowerCase(), role);
    setBusy(false);
    setErr(msg);
    if (!msg) {
      setEmail("");
      setTouched(false);
    }
  }

  return (
    <section className={`card pf-col ${role}`} aria-labelledby={`${id}-h`}>
      <header className="pf-col-head">
        <h3 id={`${id}-h`} className="card-title">
          {ROLE_LABEL[role]} <span className="pf-count">{members.length}</span>
        </h3>
        <p className="card-sub">{ABOUT[role].sees}</p>
      </header>

      {members.length === 0 ? (
        <p className="pf-empty">No one yet. Add the first {ROLE_LABEL[role].toLowerCase()} member below.</p>
      ) : (
        <ul className="pf-list">
          {members.map((m) => (
            <MemberRow key={m.email} m={m} isMe={m.email === me.toLowerCase()} onSetRole={onSetRole} onRemove={onRemove} />
          ))}
        </ul>
      )}

      <form className="pf-add" onSubmit={submit} noValidate>
        <label htmlFor={`${id}-e`} className="pf-add-label">
          Add to {ROLE_LABEL[role]} <span aria-hidden="true">*</span>
        </label>
        <div className="pf-add-row">
          <input
            id={`${id}-e`}
            type="email"
            inputMode="email"
            autoComplete="off"
            placeholder="name@hackerearth.com"
            value={email}
            required
            aria-required="true"
            aria-invalid={invalid}
            aria-describedby={invalid || err ? `${id}-err` : undefined}
            className={invalid ? "invalid" : undefined}
            onChange={(e) => {
              setEmail(e.target.value);
              setErr(null);
            }}
          />
          <button className="it-btn primary" type="submit" disabled={busy}>
            {busy ? "Adding…" : "Add"}
          </button>
        </div>
        {(invalid || err) && (
          <div id={`${id}-err`} className="pf-err" role="alert">
            {invalid ? "Enter a valid email address, like name@hackerearth.com." : err}
          </div>
        )}
      </form>
    </section>
  );
}

function MemberRow({ m, isMe, onSetRole, onRemove }: { m: AccessMember; isMe: boolean; onSetRole: ColProps["onSetRole"]; onRemove: ColProps["onRemove"] }) {
  const [pending, setPending] = useState<null | { kind: "role"; role: Role } | { kind: "remove" }>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const selectId = useId();

  async function confirm() {
    if (!pending) return;
    setBusy(true);
    const msg = await (pending.kind === "role" ? onSetRole(m.email, pending.role) : onRemove(m.email));
    setBusy(false);
    setErr(msg);
    if (!msg) setPending(null); // on success the row moves to its new column or disappears
  }

  // Roles that change what someone can see ask first; a row never offers anything that would lock you out.
  const change = (r: Role) => {
    setErr(null);
    setPending(r === m.role ? null : { kind: "role", role: r });
  };
  const sentence = pending
    ? pending.kind === "remove"
      ? `Remove ${display(m)}? They lose access straight away.`
      : pending.role === "super_admin"
        ? `Make ${display(m)} a super admin? They get full access and can manage everyone here.`
        : `Move ${display(m)} to ${ROLE_LABEL[pending.role]}?`
    : "";

  return (
    <li className="pf-row">
      <Avatar name={display(m)} size={32} />
      <div className="pf-row-text">
        <div className="pf-row-name">
          {display(m)}
          {isMe && <span className="chip neutral">You</span>}
        </div>
        <div className="pf-row-email" title={m.email}>{m.email}</div>
      </div>
      {!isMe && !pending && (
        <div className="pf-row-actions">
          <label htmlFor={selectId} className="sr-only">
            Role for {m.email}
          </label>
          <select id={selectId} value={m.role} onChange={(e) => change(e.target.value as Role)}>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABEL[r]}
              </option>
            ))}
          </select>
          <button className="it-btn danger-quiet" onClick={() => setPending({ kind: "remove" })} aria-label={`Remove ${m.email}`}>
            Remove
          </button>
        </div>
      )}
      {pending && (
        <div className="pf-confirm" role="group" aria-label="Confirm change">
          <p>{sentence}</p>
          <div>
            <button className={`it-btn ${pending.kind === "remove" ? "danger" : "primary"}`} onClick={confirm} disabled={busy}>
              {busy ? "Saving…" : pending.kind === "remove" ? "Remove" : "Confirm"}
            </button>
            <button className="it-btn" onClick={() => { setPending(null); setErr(null); }} disabled={busy}>
              Cancel
            </button>
          </div>
        </div>
      )}
      {err && <div className="pf-err pf-row-err" role="alert">{err}</div>}
    </li>
  );
}
