import { useState } from "react";
import { fetchRoutes, assessRoutes } from "./api.js";
import { fetchHourly } from "./weather.js";
import TripForm from "./components/TripForm.jsx";
import RouteList from "./components/RouteList.jsx";
import MapView from "./components/MapView.jsx";
import HourSlider from "./components/HourSlider.jsx";
import Legend from "./components/Legend.jsx";

export default function App() {
  const [result, setResult] = useState(null);
  const [selectedRouteId, setSelectedRouteId] = useState(null);
  const [hour, setHour] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [stage, setStage] = useState("");

  async function onSubmit(payload) {
    setLoading(true);
    setError("");
    try {
      setStage("Finding truck routes…");
      const p1 = await fetchRoutes(payload);
      setStage("Fetching forecast…");
      const wr = p1.weather_request;
      const [checkpoint_weather, heat_weather] = await Promise.all([
        fetchHourly(wr.checkpoint_points, wr.start, wr.checkpoint_hours),
        fetchHourly(wr.heat_points, wr.start, wr.heat_hours),
      ]);
      setStage("Scoring risk…");
      const a = await assessRoutes({
        load_lb: p1.load_lb,
        weather_request: wr,
        routes: p1.routes.map(({ id, duration_s, checkpoints }) => ({ id, duration_s, checkpoints })),
        checkpoint_weather,
        heat_weather,
      });
      const byId = new Map(p1.routes.map((r) => [r.id, r]));
      const data = {
        origin: p1.origin,
        destination: p1.destination,
        departure: p1.departure,
        notes: p1.notes,
        heatmap: a.heatmap,
        routes: a.routes.map((r) => {
          const { geometry, distance_miles, arrival } = byId.get(r.id);
          return { ...r, geometry, distance_miles, arrival };
        }),
      };
      setResult(data);
      setSelectedRouteId((data.routes.find((r) => r.recommended) || data.routes[0])?.id ?? null);
      setHour(0);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="app">
      <aside className="panel">
        <h1>Weather-Aware Truck Routing</h1>
        <TripForm onSubmit={onSubmit} loading={loading} stage={stage} error={error} />
        {result && <RouteList result={result} selectedRouteId={selectedRouteId} onSelect={setSelectedRouteId} />}
      </aside>
      <main className="map-wrap">
        <MapView result={result} selectedRouteId={selectedRouteId} onSelectRoute={setSelectedRouteId} hour={hour} />
        {!result && !loading && <div className="empty">Enter a trip to compare routes</div>}
        {loading && <div className="overlay" aria-hidden="true" />}
        {result && <Legend />}
        {result && <HourSlider departure={result.departure} value={hour} onChange={setHour} />}
      </main>
    </div>
  );
}
