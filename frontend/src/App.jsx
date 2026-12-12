import { useState } from "react";
import { fetchRoutes } from "./api.js";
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

  async function onSubmit(payload) {
    setLoading(true);
    setError("");
    try {
      const data = await fetchRoutes(payload);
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
        <TripForm onSubmit={onSubmit} loading={loading} error={error} />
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
