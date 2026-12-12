export const RISK_COLORS = ["#2f9e44", "#f2c12e", "#f08c00", "#e03131", "#7b2cbf"];
export const RISK_NAMES = ["Low", "Moderate", "High", "Severe", "No Travel"];

export function formatDuration(s) {
  const m = Math.round(s / 60);
  return `${Math.floor(m / 60)} h ${String(m % 60).padStart(2, "0")} min`;
}

export function formatTime(iso) {
  const d = new Date(iso);
  const day = d.toLocaleDateString("en-US", { weekday: "short" });
  const t = d.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit", hour12: false });
  return `${day} ${t}`;
}
