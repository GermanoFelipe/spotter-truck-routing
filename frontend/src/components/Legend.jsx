import { RISK_COLORS, RISK_NAMES } from "../risk.js";

export default function Legend() {
  return (
    <div className="legend">
      <ul>
        {RISK_NAMES.map((n, i) => (
          <li key={n}><i style={{ background: RISK_COLORS[i] }} />{n}</li>
        ))}
      </ul>
      <p>Shaded area: weather risk at the selected forecast hour</p>
    </div>
  );
}
