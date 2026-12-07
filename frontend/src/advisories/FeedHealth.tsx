import { formatRelativeTime } from "../format";
import type { AdvisoryFeed } from "./types";

function feedState(f: AdvisoryFeed): { tone: string; text: string } {
  if (f.last_error) return { tone: "critical", text: "Erroring" };
  if (!f.last_ok_at) return { tone: "neutral", text: "Not polled yet" };
  return { tone: "good", text: `OK ${formatRelativeTime(f.last_ok_at)}` };
}

/** Collapsed by default: a silent feed is how advisories get missed, so any failure shows in the summary line. */
export function FeedHealth({ feeds, loading }: { feeds: AdvisoryFeed[]; loading: boolean }) {
  const failing = feeds.filter((f) => f.last_error).length;
  return (
    <details className="card adv-feeds">
      <summary>
        <span className="card-title">Feed health</span>
        <span className={`chip ${failing ? "critical" : "good"}`}>
          <span aria-hidden="true">{failing ? "✗" : "✓"}</span>{" "}
          {loading ? "Checking…" : failing ? `${failing} of ${feeds.length} feeds failing` : `${feeds.length} feeds healthy`}
        </span>
      </summary>
      <ul className="adv-feed-list">
        {feeds.map((f) => {
          const s = feedState(f);
          return (
            <li key={f.id} title={f.last_error ?? undefined}>
              <span className={`adv-dot ${s.tone}`} aria-hidden="true" />
              <span className="adv-feed-name">{f.name}</span>
              <span className="card-sub">{s.text}</span>
              {f.last_error && <span className="adv-feed-err">{f.last_error}</span>}
            </li>
          );
        })}
      </ul>
    </details>
  );
}
