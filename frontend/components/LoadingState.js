export default function LoadingState({ label, cards = 1 }) {
  return (
    <div className="page-skeleton" role="status" aria-live="polite">
      <span className="chart-caption">{label}</span>
      <div className={cards > 1 ? "grid kpis" : ""} aria-hidden="true">
        {Array.from({ length: cards }, (_, i) => (
          <div className="skeleton-card" key={i}>
            <i className="skeleton-line short" /><i className="skeleton-line large" />
            <i className="skeleton-line medium" />
          </div>
        ))}
      </div>
    </div>
  );
}
