import { hue, initials } from "./util";

export function Avatar({ name, size = 26 }: { name: string; size?: number }) {
  return (
    <span className={`it-avatar h${hue(name)}`} style={{ width: size, height: size, fontSize: size * 0.4 }} aria-hidden="true">
      {initials(name)}
    </span>
  );
}
