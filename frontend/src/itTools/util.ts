export const isEmail = (s: string) => /\S@\S/.test(s);

export const initials = (name: string) =>
  name
    .split(/[\s/]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((w) => w[0]!.toUpperCase())
    .join("") || "?";

/** Stable 0-5 bucket so a person keeps the same avatar colour everywhere. */
export const hue = (name: string) => [...name].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 6, 0);

const parse = (iso: string) => {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y!, m! - 1, d);
};

export const daysLeft = (iso: string) => Math.round((parse(iso).getTime() - new Date().setHours(0, 0, 0, 0)) / 86_400_000);

export const fmtDate = (iso: string) => parse(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
