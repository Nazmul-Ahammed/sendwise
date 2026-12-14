import { ChartNoAxesColumnIncreasing } from "lucide-react";

export default function BarChart({ data, unit = "clicks" }) {
  if (!data?.length) return <p className="chart-caption">No activity in this period.</p>;
  if (data.every(({ value }) => value === 0)) {
    return (
      <div className="chart-empty">
        <span className="metric-icon"><ChartNoAxesColumnIncreasing aria-hidden="true" /></span>
        <div><b>{unit === "emails sent" ? "No emails sent" : "No activity"}</b>
          <p className="chart-caption">No recorded activity in this period.</p></div>
      </div>
    );
  }
  const max = Math.max(...data.map(({ value }) => value), 1);
  return (
    <div aria-label={"Daily " + unit} role="group">
      <div className="bars" aria-hidden="true">
        {data.map(({ day, value }) => (
          <div className="bar-col" key={day}>
            <div className="bar" style={{ height: value ? Math.max(4, Math.round((value / max) * 100)) + "%" : 2 }}>
              <span className="tip">{value.toLocaleString()} {unit}</span>
            </div>
            <span className="bar-day">{day}</span>
          </div>
        ))}
      </div>
      <div className="chart-values">
        {data.map(({ day, value }) => (
          <span key={day} aria-label={day + ": " + value + " " + unit}>{value.toLocaleString()}</span>
        ))}
      </div>
    </div>
  );
}
