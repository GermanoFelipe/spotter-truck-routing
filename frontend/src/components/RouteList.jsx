import { memo } from "react";
import { RISK_COLORS, RISK_NAMES, formatDuration, formatTime } from "../risk.js";

function levelMiles(route) {
  const m = [0, 0, 0, 0, 0];
  route.checkpoints.forEach((c) => (m[c.level] += c.segment_miles));
  return m;
}

// first ranking key (in rank order) where the best route beats the runner-up
function whyRecommended(a, b) {
  const x = a.summary, y = b.summary;
  if ((x.no_travel_miles > 0) !== (y.no_travel_miles > 0)) return "No No-Travel segments";
  if (x.severe_miles !== y.severe_miles) return "Fewest severe-risk miles";
  if (x.high_miles !== y.high_miles) return "Fewest high-risk miles";
  if (x.avg_risk !== y.avg_risk) return "Lowest average risk";
  return "Fastest among equally safe routes";
}

function RouteList({ result, selectedRouteId, onSelect }) {
  const routes = [...result.routes].sort((a, b) => a.rank - b.rank);
  const why = routes.length > 1 ? whyRecommended(routes[0], routes[1]) : null;
  return (
    <section className="results" aria-label="Routes">
      {result.notes?.map((n) => <p className="note" key={n}>{n}</p>)}
      {/* keyed by departure+ids so the entrance animation only replays for new results */}
      <div key={result.departure + routes.map((r) => r.id).join()}>
        {routes.map((r, i) => {
          const miles = levelMiles(r);
          const total = miles.reduce((a, b) => a + b, 0) || 1;
          return (
            <button
              key={r.id}
              className={"card" + (r.id === selectedRouteId ? " selected" : "")}
              style={{ "--i": i }}
              aria-pressed={r.id === selectedRouteId}
              onClick={() => onSelect(r.id)}
            >
              <div className="card-head">
                <strong>Route {r.rank}</strong>
                <span className="tags">
                  {r.summary.no_travel_miles > 0 && <span className="badge danger">No travel</span>}
                  {r.recommended && <span className="badge">Recommended</span>}
                </span>
              </div>
              <div className="stats">
                <span><b>{r.distance_miles.toFixed(0)}</b> mi</span>
                <span><b>{formatDuration(r.duration_s)}</b></span>
                <span>Arrive <b>{formatTime(r.arrival)}</b></span>
              </div>
              <div className="stats sub">
                <span>No travel <b>{r.summary.no_travel_miles.toFixed(0)}</b> mi</span>
                <span>Severe <b>{r.summary.severe_miles.toFixed(0)}</b> mi</span>
                <span>High <b>{r.summary.high_miles.toFixed(0)}</b> mi</span>
                <span>Avg risk <b>{r.summary.avg_risk.toFixed(2)}</b></span>
              </div>
              {r.recommended && why && <div className="why">{why}</div>}
              <div className="bar" role="img" aria-label={RISK_NAMES.map((n, k) => `${n} ${miles[k].toFixed(0)} mi`).join(", ")}>
                {miles.map((m, k) => m > 0 && <i key={k} style={{ width: `${(m / total) * 100}%`, background: RISK_COLORS[k] }} />)}
              </div>
            </button>
          );
        })}
      </div>
    </section>
  );
}

export default memo(RouteList);
