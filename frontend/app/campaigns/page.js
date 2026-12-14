"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Mail, Plus, Search } from "lucide-react";
import Link from "next/link";
import AppShell from "../../components/AppShell";
import LoadingState from "../../components/LoadingState";
import CampaignTable from "../../components/CampaignTable";
import RefreshRatesButton from "../../components/RefreshRatesButton";
import { api } from "../../lib/api";

const FILTERS = [
  { id: "all", label: "All" },
  { id: "live", label: "Running" },
  { id: "draft", label: "Not sent" },
];
export default function CampaignsPage() {
  const [result, setResult] = useState(null);
  const [rates, setRates] = useState({});
  const [error, setError] = useState("");
  const [metricsError, setMetricsError] = useState("");
  const [loading, setLoading] = useState(true);
  const [filter, setFilter] = useState("all");
  const [page, setPage] = useState(1);
  const [searchText, setSearchText] = useState("");
  const [query, setQuery] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => {
      setPage(1);
      setQuery(searchText.trim());
    }, 250);
    return () => clearTimeout(timer);
  }, [searchText]);
  const inFlight = useRef(null);
  const hasSending = result?.has_sending || false;

  const load = useCallback(async ({ replace = false } = {}) => {
    if (inFlight.current && !replace) return;
    inFlight.current?.abort();
    const controller = new AbortController();
    const { signal } = controller;
    inFlight.current = controller;
    setLoading(true);
    try {
      const next = await api.sendsPage(page, filter, signal, query);
      if (signal.aborted) return;
      setResult(next);
      setError("");
      setLoading(false);
      try {
        const metrics = await api.sendsMetrics(next.items.map((row) => row.slug), signal);
        if (!signal.aborted) {
          setRates(metrics);
          setMetricsError("");
        }
      } catch (e) {
        if (!signal.aborted) setMetricsError(e.message);
      }
    } catch (e) {
      if (!signal.aborted) setError(e.message);
    } finally {
      if (inFlight.current === controller) {
        inFlight.current = null;
        setLoading(false);
      }
    }
  }, [filter, page, query]);

  useEffect(() => {
    load({ replace: true });
    return () => inFlight.current?.abort();
  }, [load]);

  useEffect(() => {
    const tick = () => { if (document.visibilityState === "visible") load(); };
    const id = setInterval(tick, hasSending ? 5000 : 30000);
    document.addEventListener("visibilitychange", tick);
    return () => { clearInterval(id); document.removeEventListener("visibilitychange", tick); };
  }, [load, hasSending]);

  const shown = (result?.items || []).map((row) => ({ ...row, rates: rates[row.slug] }));
  const counts = result?.counts || { all: 0, live: 0, draft: 0 };
  const updatedAt = shown.reduce(
    (acc, c) => (c.rates?.computed_at && c.rates.computed_at > acc ? c.rates.computed_at : acc),
    ""
  ) || null;

  return (
    <AppShell active="/campaigns">
      <div className="page-head">
        <div>
          <h1>Sends</h1>
          <p className="sub">
            Every campaign and journey, with how each one is performing.
          </p>
        </div>
        <div className="actions">
          <span className="hint" title="This list refreshes by itself while the tab is open.">
            ⟳ auto-updating
          </span>
          <RefreshRatesButton updatedAt={updatedAt} onDone={() => load({ replace: true })} />
          <Link className="btn btn-primary" href="/campaigns/new"><Plus size={17} aria-hidden="true" /> New Send</Link>
        </div>
      </div>

      {error && <div className="note n-warn refresh-note" role="alert">
        <span>{result ? "Showing the last loaded sends. " : ""}{error}</span>
        <button className="btn btn-secondary btn-sm" disabled={loading} onClick={() => load({ replace: true })}>Retry</button>
      </div>}
      {metricsError && <div className="note n-warn"><span>Metrics unavailable. {metricsError}</span></div>}
      {!result && !error && (
        <LoadingState label="Loading sends…" />
      )}

      {result && counts.all === 0 && !query && (
        <div className="card">
          <div className="empty">
            <div className="e-ico">
              <Mail size={21} aria-hidden="true" />
            </div>
            <b>No sends yet</b>
            <p>Create your first campaign or journey and it will show up here with its results.</p>
            <Link className="btn btn-primary" href="/campaigns/new"><Plus size={17} aria-hidden="true" /> New Send</Link>
          </div>
        </div>
      )}

      {result && (counts.all > 0 || query) && (
        <div className="card section-card" aria-busy={loading}>
          <div className="send-list-head">
            <div className="send-list-tools">
              <div>
                <h3>My sends</h3>
                <span className="hint">{counts.all} {query ? "matching sends" : "in app"}</span>
              </div>
              <div className="search-field">
                <Search size={17} aria-hidden="true" />
                <input className="input" type="search" aria-label="Search sends by title or product"
                  placeholder="Search title or product" value={searchText}
                  onChange={(event) => setSearchText(event.target.value)} />
              </div>
            </div>
            <div className="send-tabs" role="group" aria-label="Filter sends">
              {FILTERS.map((f) => (
                <button
                  key={f.id}
                  className="send-tab"
                  aria-pressed={filter === f.id}
                  onClick={() => { setFilter(f.id); setPage(1); }}
                >
                  {f.label} <span className="send-tab-count">{counts[f.id]}</span>
                </button>
              ))}
            </div>
          </div>

          {shown.length === 0 ? (
            <div className="empty">
              <b>Nothing in this filter</b>
              <p>{query ? "Try another title or product." : "No sends match this status."}</p>
              {query && <button className="btn btn-secondary btn-sm" onClick={() => setSearchText("")}>Clear search</button>}
            </div>
          ) : (
            <CampaignTable campaigns={shown} onChanged={() => load({ replace: true })} />
          )}
          {result.pages > 1 && (
            <div className="pager">
              <span className="pager-info" aria-live="polite">
                {loading ? "Updating…" : `Page ${result.page} of ${result.pages}`}
              </span>
              <span className="pager-controls">
                <button type="button" className="btn btn-secondary btn-sm" disabled={loading || result.page <= 1}
                  onClick={() => setPage(result.page - 1)}><ArrowLeft size={14} aria-hidden="true" /> Previous</button>
                <button type="button" className="btn btn-secondary btn-sm" disabled={loading || result.page >= result.pages}
                  onClick={() => setPage(result.page + 1)}>Next <ArrowRight size={14} aria-hidden="true" /></button>
              </span>
            </div>
          )}
        </div>
      )}
    </AppShell>
  );
}
