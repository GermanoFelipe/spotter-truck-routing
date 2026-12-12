const URL = "https://api.open-meteo.com/v1/forecast";
const BATCH = 100;
const CONCURRENCY = 4;
const cache = new Map();

const hourStr = (ms) => new Date(ms).toISOString().slice(0, 13) + ":00";
const series = (arr, hours) => Array.from({ length: hours }, (_, i) => Number(arr?.[i]) || 0);

async function fetchBatch(points, startIso, hours) {
  const t0 = Date.parse(startIso);
  const q = new URLSearchParams({
    latitude: points.map((p) => p[0].toFixed(4)).join(","),
    longitude: points.map((p) => p[1].toFixed(4)).join(","),
    hourly: "wind_speed_10m,rain,snowfall",
    wind_speed_unit: "mph",
    precipitation_unit: "inch",
    timezone: "GMT",
    start_hour: hourStr(t0),
    end_hour: hourStr(t0 + (hours - 1) * 3600000),
  });
  const res = await fetch(`${URL}?${q}`);
  if (res.status === 429) throw new Error("Weather service rate limit reached, try again in a minute");
  if (!res.ok) throw new Error(`Weather service unavailable (HTTP ${res.status})`);
  const body = await res.json();
  return (Array.isArray(body) ? body : [body]).map((loc) => ({
    wind: series(loc.hourly?.wind_speed_10m, hours),
    rain: series(loc.hourly?.rain, hours),
    snow: series(loc.hourly?.snowfall, hours),
  }));
}

export async function fetchHourly(points, startIso, hours) {
  const out = new Array(points.length);
  const keys = points.map((p) => `${p[0]},${p[1]}|${startIso}|${hours}`);
  const todo = [];
  points.forEach((_, i) => (cache.has(keys[i]) ? (out[i] = cache.get(keys[i])) : todo.push(i)));
  const batches = [];
  for (let i = 0; i < todo.length; i += BATCH) batches.push(todo.slice(i, i + BATCH));
  let next = 0;
  const worker = async () => {
    while (next < batches.length) {
      const idx = batches[next++];
      const res = await fetchBatch(idx.map((i) => points[i]), startIso, hours);
      idx.forEach((i, j) => {
        out[i] = res[j];
        cache.set(keys[i], res[j]);
      });
    }
  };
  await Promise.all(Array.from({ length: Math.min(CONCURRENCY, batches.length) }, worker));
  return out;
}
