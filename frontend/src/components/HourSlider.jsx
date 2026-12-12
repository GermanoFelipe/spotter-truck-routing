import { formatTime } from "../risk.js";

const TICKS = [0, 12, 24, 36, 48];

export default function HourSlider({ departure, value, onChange }) {
  const t = new Date(new Date(departure).getTime() + value * 3600e3).toISOString();
  return (
    <div className="slider">
      <label htmlFor="hour">
        <span>Forecast · <span className="when">{formatTime(t)}</span></span>
        <span className="offset">+{value} h from departure</span>
      </label>
      <input id="hour" type="range" min="0" max="48" step="1" value={value} onChange={(e) => onChange(+e.target.value)} />
      <div className="ticks" aria-hidden="true">
        {TICKS.map((h) => <span key={h}>{h} h</span>)}
      </div>
    </div>
  );
}
