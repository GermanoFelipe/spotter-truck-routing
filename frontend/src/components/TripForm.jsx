import { useState } from "react";

function nextHour() {
  const d = new Date();
  d.setHours(d.getHours() + 1, 0, 0, 0);
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:00`;
}

export default function TripForm({ onSubmit, loading, stage, error }) {
  const [origin, setOrigin] = useState("");
  const [destination, setDestination] = useState("");
  const [departure, setDeparture] = useState(nextHour);
  const [load, setLoad] = useState(40000);
  const [interval, setInterval] = useState(25);

  function submit(e) {
    e.preventDefault();
    onSubmit({
      origin: origin.trim(),
      destination: destination.trim(),
      departure: new Date(departure).toISOString(),
      load_lb: load === "" ? "" : Number(load),
      interval_miles: interval,
    });
  }

  return (
    <form className="form" onSubmit={submit}>
      <label>
        Origin
        <input value={origin} onChange={(e) => setOrigin(e.target.value)} placeholder="e.g. Dallas, TX" required />
      </label>
      <label>
        Destination
        <input value={destination} onChange={(e) => setDestination(e.target.value)} placeholder="e.g. Denver, CO" required />
      </label>
      <div className="row">
        <label>
          Departure
          <input type="datetime-local" value={departure} onChange={(e) => setDeparture(e.target.value)} required />
        </label>
        <label>
          Load (lb)
          <input type="number" min="0" step="500" value={load} onChange={(e) => setLoad(e.target.value)} required />
        </label>
      </div>
      <fieldset>
        <legend>Checkpoint interval</legend>
        <div className="seg">
          {[10, 25, 50].map((n) => (
            <label key={n} className={interval === n ? "on" : ""}>
              <input type="radio" name="interval" checked={interval === n} onChange={() => setInterval(n)} />
              {n} mi
            </label>
          ))}
        </div>
      </fieldset>
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary" type="submit" disabled={loading}>
        {loading && <span className="spinner" aria-hidden="true" />}
        {loading ? stage || "Planning routes…" : "Compare routes"}
      </button>
    </form>
  );
}
