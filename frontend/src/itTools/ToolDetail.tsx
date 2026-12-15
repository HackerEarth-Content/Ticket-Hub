import { useState } from "react";
import { formatRelativeTime } from "../format";
import { safeUrl } from "../advisories/types";
import { ActivityLog } from "./ActivityLog";
import { Avatar } from "./Avatar";
import type { AdminInput, ItTool, ToolAdmin } from "./types";
import { isEmail } from "./util";

function AdminCard({ a, hasAdmins, onSave, onRemove }: { a: ToolAdmin | null; hasAdmins: boolean; onSave: (x: AdminInput) => Promise<void>; onRemove?: () => Promise<void> }) {
  const [editing, setEditing] = useState(false);
  const [adding, setAdding] = useState(false);
  const [v, setV] = useState<AdminInput>({ name: a?.name ?? "", email: a?.email ?? "", role: a?.role ?? null });
  const [bad, setBad] = useState<{ name?: boolean; email?: boolean }>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(false);

  async function act(fn: () => Promise<void>, after: () => void) {
    setBusy(true);
    setErr(false);
    try {
      await fn();
      after();
    } catch {
      setErr(true);
    } finally {
      setBusy(false);
    }
  }

  if (a && !editing) {
    return (
      <li className="it-admin">
        <Avatar name={a.name} size={32} />
        <div className="it-admin-who">
          <b>{a.name}</b>
          <span>{a.email ?? "No email"}</span>
        </div>
        {a.role && <span className="chip neutral">{a.role}</span>}
        <span className="it-admin-acts">
          <button className="it-link" onClick={() => setEditing(true)} aria-label={`Edit ${a.name}`}>Edit</button>
          <button className="it-link danger" disabled={busy} onClick={() => act(() => onRemove!(), () => undefined)} aria-label={`Remove ${a.name}`}>Remove</button>
        </span>
        {err && <span className="it-err" role="alert">Couldn't remove</span>}
      </li>
    );
  }
  if (!a && hasAdmins && !adding) {
    return (
      <li>
        <button className="it-btn it-add-admin" onClick={() => setAdding(true)}>+ Add another administrator</button>
      </li>
    );
  }
  const close = () => {
    setBad({});
    setErr(false);
    if (a) setEditing(false);
    else {
      setV({ name: "", email: "", role: null });
      setAdding(false);
    }
  };
  async function save() {
    const found = { name: !v.name.trim(), email: !isEmail(v.email ?? "") };
    setBad(found);
    if (found.name || found.email) return;
    await act(() => onSave({ name: v.name.trim(), email: (v.email ?? "").trim(), role: v.role?.trim() || null }), close);
  }
  const msg = bad.name || bad.email ? `Enter ${bad.name && bad.email ? "a name and a valid email" : bad.name ? "a name" : "a valid email"}` : null;
  return (
    <li className="it-admin editing">
      <span className="it-admin-title">{a ? `Edit ${a.name}` : hasAdmins ? "Add another administrator" : "No administrator yet. Add one."}</span>
      <input aria-label="Administrator name" aria-required="true" aria-invalid={bad.name || undefined} className={bad.name ? "invalid" : undefined} placeholder="Name *" value={v.name} onChange={(e) => (setV({ ...v, name: e.target.value }), setBad({ ...bad, name: false }))} />
      <input aria-label="Administrator email" aria-required="true" aria-invalid={bad.email || undefined} className={bad.email ? "invalid" : undefined} type="email" placeholder="Email *" value={v.email ?? ""} onChange={(e) => (setV({ ...v, email: e.target.value }), setBad({ ...bad, email: false }))} />
      <input aria-label="Administrator role" placeholder="Role, e.g. Owner" value={v.role ?? ""} onChange={(e) => setV({ ...v, role: e.target.value || null })} />
      <span className="it-admin-acts">
        <button className="it-btn primary" disabled={busy} onClick={save}>{busy ? "Saving…" : a ? "Save" : "Add administrator"}</button>
        {(a || hasAdmins) && <button className="it-btn" onClick={close}>Cancel</button>}
        {msg && <span className="it-err" role="alert">{msg}</span>}
        {err && <span className="it-err" role="alert">Couldn't save. Try again.</span>}
      </span>
    </li>
  );
}

interface Props {
  tool: ItTool;
  rev: number;
  onEdit: () => void;
  onDelete: () => Promise<void>;
  saveAdmin: (adminId: number | null, a: AdminInput) => Promise<void>;
  removeAdmin: (id: number) => Promise<void>;
}

export function ToolDetail({ tool: t, rev, onEdit, onDelete, saveAdmin, removeAdmin }: Props) {
  const [confirm, setConfirm] = useState(false);
  const facts: [string, string | null][] = [
    ["Default access", t.default_access],
    ["Sign-in", t.access_type],
    ["Extra access approved by", t.approver],
    ["Vendor", t.vendor],
    ["Plan", t.plan],
    ["Term", t.license_term],
    ["Security advisories", t.watch_advisories ? "Watching" : "Not watched"],
  ];
  return (
    <div className="it-detail">
      <section aria-label="Administrators">
        <h3>Administrators</h3>
        <ul className="it-admins">
          {t.admins.map((a) => (
            <AdminCard key={a.id} a={a} hasAdmins onSave={(x) => saveAdmin(a.id, x)} onRemove={() => removeAdmin(a.id)} />
          ))}
          <AdminCard a={null} hasAdmins={t.admins.length > 0} onSave={(x) => saveAdmin(null, x)} />
        </ul>
      </section>
      <section aria-label="Details">
        <h3>Details</h3>
        <dl className="it-facts">
          {facts.map(([k, val]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd className={val ? undefined : "none"}>{val ?? "Not set"}</dd>
            </div>
          ))}
        </dl>
        {safeUrl(t.users_list_url) && (
          <p className="it-note">
            <a href={safeUrl(t.users_list_url)!} target="_blank" rel="noopener noreferrer">Member list</a>
          </p>
        )}
        {t.remarks && <p className="it-note">Remarks: {t.remarks}</p>}
        {t.aliases.length > 0 && <p className="it-note">Flagged in advisories as: {t.aliases.join(", ")}</p>}
        {t.updated_by && <p className="it-note">Last changed by {t.updated_by}, {formatRelativeTime(t.updated_at)}</p>}
        <h3 className="it-sub">History</h3>
        <ActivityLog kind="tool" scope={`tool:${t.id}`} limit={5} rev={rev} compact />
        <div className="it-actions">
          <button className="it-btn" onClick={onEdit}>Edit tool</button>
          {confirm ? (
            <>
              <button className="it-btn danger" onClick={onDelete}>Delete {t.name}</button>
              <button className="it-btn" onClick={() => setConfirm(false)}>Keep</button>
            </>
          ) : (
            <button className="it-btn danger-quiet" onClick={() => setConfirm(true)}>Delete</button>
          )}
        </div>
      </section>
    </div>
  );
}
