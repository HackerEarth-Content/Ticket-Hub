import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import type { AdminInput, ItTool, ToolInput } from "./types";
import { isEmail } from "./util";

const blank: ToolInput = {
  name: "", department: null, owner: null, description: null, licensing: null, default_access: null, access_type: null,
  approver: null, vendor: null, plan: null, license_term: null, users_list_url: null, remarks: null, license_expiry: null,
  licenses_total: null, licenses_used: null, aliases: [], watch_advisories: true,
};

type TextKey = Exclude<keyof ToolInput, "aliases" | "licenses_total" | "licenses_used" | "license_expiry" | "watch_advisories">;
type Errors = Partial<Record<"name" | "department" | "owner" | "admin_name" | "admin_email", string>>;
const ORDER: (keyof Errors)[] = ["name", "department", "owner", "admin_name", "admin_email"];

function Field({ id, label, required, error, hint, wide, children }: { id: string; label: string; required?: boolean; error?: string; hint?: string; wide?: boolean; children: ReactNode }) {
  return (
    <div className={`it-field${wide ? " wide" : ""}${error ? " invalid" : ""}`}>
      <label htmlFor={id} className="it-label">
        {label}
        {required && <span className="it-star" aria-hidden="true"> *</span>}
      </label>
      {children}
      {error ? <span id={`${id}-msg`} className="it-error" role="alert">{error}</span> : hint && <span id={`${id}-msg`} className="it-hint">{hint}</span>}
    </div>
  );
}

/** Add or edit a tool in a dialog. Required fields are starred; submitting with gaps glows each missing field,
 * says what's missing and jumps to the first one. A new tool must come with its first administrator. */
export function ToolForm({ tool, onSave, onCancel }: { tool: ItTool | null; onSave: (t: ToolInput, admin: AdminInput | null) => Promise<void>; onCancel: () => void }) {
  const [v, setV] = useState<ToolInput>(tool ? { ...blank, ...tool } : blank);
  const [admin, setAdmin] = useState<AdminInput>({ name: "", email: "", role: null });
  const [aliases, setAliases] = useState((tool?.aliases ?? []).join(", "));
  const [errors, setErrors] = useState<Errors>({});
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(false);
  const panel = useRef<HTMLDivElement>(null);
  const isNew = tool === null;

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const lock = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = lock;
      opener?.focus();
    };
  }, []);

  function keys(e: React.KeyboardEvent) {
    if (e.key === "Escape") return onCancel();
    if (e.key !== "Tab") return;
    const f = panel.current?.querySelectorAll<HTMLElement>("input,button,select,textarea,[href]");
    if (!f?.length) return;
    const first = f[0]!, last = f[f.length - 1]!;
    if (e.shiftKey && document.activeElement === first) (e.preventDefault(), last.focus());
    else if (!e.shiftKey && document.activeElement === last) (e.preventDefault(), first.focus());
  }

  const clear = (k: keyof Errors) => errors[k] && setErrors((e) => ({ ...e, [k]: undefined }));
  const aria = (id: string, k: keyof Errors) => ({ id, "aria-invalid": errors[k] ? true : undefined, "aria-describedby": errors[k] ? `${id}-msg` : undefined });

  const text = (k: TextKey, id: string, props: { maxLength?: number; placeholder?: string; err?: keyof Errors } = {}) => (
    <input
      {...(props.err ? aria(id, props.err) : { id })}
      value={v[k] ?? ""}
      maxLength={props.maxLength ?? 200}
      placeholder={props.placeholder}
      onChange={(e) => {
        setV({ ...v, [k]: e.target.value });
        if (props.err) clear(props.err);
      }}
    />
  );
  const num = (s: string) => (s.trim() === "" ? null : Math.max(0, Math.floor(Number(s))) || 0);

  function validate(): Errors {
    const e: Errors = {};
    if (!v.name.trim()) e.name = "Enter the tool's name";
    if (!(v.department ?? "").trim()) e.department = "Enter the department that uses it";
    if (!(v.owner ?? "").trim()) e.owner = "Enter who owns this tool";
    if (isNew) {
      if (!admin.name.trim()) e.admin_name = "Enter the administrator's name";
      if (!isEmail(admin.email ?? "")) e.admin_email = admin.email?.trim() ? "Enter a valid email" : "Enter the administrator's email";
    }
    return e;
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const found = validate();
    setErrors(found);
    const firstBad = ORDER.find((k) => found[k]);
    if (firstBad) {
      panel.current?.querySelector<HTMLElement>(`#it-${firstBad}`)?.focus();
      return;
    }
    setBusy(true);
    setErr(false);
    const clean = Object.fromEntries(Object.entries(v).map(([k, x]) => [k, typeof x === "string" ? x.trim() || null : x])) as unknown as ToolInput;
    clean.name = v.name.trim();
    clean.aliases = aliases.split(",").map((a) => a.trim()).filter(Boolean);
    try {
      await onSave(clean, isNew ? { name: admin.name.trim(), email: (admin.email ?? "").trim(), role: admin.role?.trim() || null } : null);
    } catch {
      setErr(true);
      setBusy(false);
    }
  }

  const missing = Object.values(errors).filter(Boolean).length;
  return (
    <div className="it-overlay" onMouseDown={(e) => e.target === e.currentTarget && onCancel()}>
      <div className="it-dialog" role="dialog" aria-modal="true" aria-labelledby="it-dialog-title" ref={panel} onKeyDown={keys}>
        <header>
          <div>
            <h2 id="it-dialog-title">{isNew ? "Add a tool" : `Edit ${tool.name}`}</h2>
            <p><span className="it-star" aria-hidden="true">*</span> Required</p>
          </div>
          <button type="button" className="it-x" aria-label="Close" onClick={onCancel}>×</button>
        </header>
        <form onSubmit={submit} noValidate>
          <div className="it-body">
            <section role="group" aria-labelledby="it-sec-1">
              <h3 id="it-sec-1" className="it-h">Tool</h3>
              <div className="it-grid">
              <Field id="it-name" label="Name" required error={errors.name} wide>
                <input {...aria("it-name", "name")} value={v.name} autoFocus maxLength={200} onChange={(e) => (setV({ ...v, name: e.target.value }), clear("name"))} />
              </Field>
              <Field id="it-department" label="Department" required error={errors.department}>{text("department", "it-department", { err: "department" })}</Field>
              <Field id="it-owner" label="Owner" required error={errors.owner} hint="The person accountable for this tool">{text("owner", "it-owner", { err: "owner" })}</Field>
              <Field id="it-description" label="What it's for" wide>{text("description", "it-description", { maxLength: 500 })}</Field>
              </div>
            </section>
            {isNew && (
              <section role="group" aria-labelledby="it-sec-2">
                <h3 id="it-sec-2" className="it-h">First administrator</h3>
              <div className="it-grid">
                <Field id="it-admin_name" label="Name" required error={errors.admin_name}>
                  <input {...aria("it-admin_name", "admin_name")} value={admin.name} maxLength={200} onChange={(e) => (setAdmin({ ...admin, name: e.target.value }), clear("admin_name"))} />
                </Field>
                <Field id="it-admin_email" label="Email" required error={errors.admin_email}>
                  <input {...aria("it-admin_email", "admin_email")} type="email" value={admin.email ?? ""} maxLength={200} onChange={(e) => (setAdmin({ ...admin, email: e.target.value }), clear("admin_email"))} />
                </Field>
                <Field id="it-admin_role" label="Role" hint="e.g. Owner, Admin, Super admin" wide>
                  <input id="it-admin_role" value={admin.role ?? ""} maxLength={100} onChange={(e) => setAdmin({ ...admin, role: e.target.value || null })} />
                </Field>
                </div>
              </section>
            )}
            <section role="group" aria-labelledby="it-sec-3">
              <h3 id="it-sec-3" className="it-h">Access</h3>
              <div className="it-grid">
              <Field id="it-default_access" label="Default access">{text("default_access", "it-default_access", { placeholder: "e.g. Administrator" })}</Field>
              <Field id="it-access_type" label="Sign-in">{text("access_type", "it-access_type", { placeholder: "e.g. SSO" })}</Field>
              <Field id="it-approver" label="Approver for extra access" wide>{text("approver", "it-approver")}</Field>
              <Field id="it-users_list_url" label="Member list link" hint="Sheet or drive link listing who has access" wide>
                <input id="it-users_list_url" type="url" value={v.users_list_url ?? ""} maxLength={500} placeholder="https://…" onChange={(e) => setV({ ...v, users_list_url: e.target.value })} />
              </Field>
              </div>
            </section>
            <section role="group" aria-labelledby="it-sec-4">
              <h3 id="it-sec-4" className="it-h">License</h3>
              <div className="it-grid">
              <Field id="it-vendor" label="Vendor">{text("vendor", "it-vendor")}</Field>
              <Field id="it-plan" label="Plan">{text("plan", "it-plan", { placeholder: "e.g. Business plus" })}</Field>
              <Field id="it-license_term" label="Term">{text("license_term", "it-license_term", { placeholder: "yearly, 3 yrs…" })}</Field>
              <Field id="it-license_expiry" label="Expires on">
                <input id="it-license_expiry" type="date" value={v.license_expiry ?? ""} onChange={(e) => setV({ ...v, license_expiry: e.target.value || null })} />
              </Field>
              <Field id="it-licenses_total" label="Seats bought">
                <input id="it-licenses_total" type="number" min={0} value={v.licenses_total ?? ""} onChange={(e) => setV({ ...v, licenses_total: num(e.target.value) })} />
              </Field>
              <Field id="it-licenses_used" label="Seats used">
                <input id="it-licenses_used" type="number" min={0} value={v.licenses_used ?? ""} onChange={(e) => setV({ ...v, licenses_used: num(e.target.value) })} />
              </Field>
              <Field id="it-remarks" label="Remarks" wide>{text("remarks", "it-remarks", { maxLength: 500 })}</Field>
              </div>
            </section>
            <section role="group" aria-labelledby="it-sec-5">
              <h3 id="it-sec-5" className="it-h">Security advisories</h3>
              <div className="it-grid">
              <label className="it-check wide">
                <input type="checkbox" checked={v.watch_advisories} onChange={(e) => setV({ ...v, watch_advisories: e.target.checked })} />
                <span>
                  Watch for security advisories
                  <span className="it-hint">Looks for new vulnerabilities in this tool and flags and posts them when it finds one.</span>
                </span>
              </label>
              <Field id="it-aliases" label="Product names to look for" hint="Comma separated, e.g. “zoom workplace”. If you list names, only these are searched and matched, so use precise ones. Leave blank to use the tool's name." wide>
                <input id="it-aliases" value={aliases} placeholder="microsoft office, microsoft 365" onChange={(e) => setAliases(e.target.value)} />
              </Field>
              </div>
            </section>
          </div>
          <footer>
            {missing > 0 ? (
              <span className="it-err" role="alert">{missing} required field{missing > 1 ? "s" : ""} missing</span>
            ) : (
              err && <span className="it-err" role="alert">Couldn't save. Check the fields and try again.</span>
            )}
            <button type="button" className="it-btn" onClick={onCancel} disabled={busy}>Cancel</button>
            <button className="it-btn primary" disabled={busy}>{busy ? "Saving…" : isNew ? "Add tool" : "Save changes"}</button>
          </footer>
        </form>
      </div>
    </div>
  );
}
