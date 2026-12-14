"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Activity, ArrowUpRight, ChartNoAxesColumnIncreasing, Mail, Plus } from "lucide-react";
import Link from "next/link";
import AppShell from "../../components/AppShell";
import LoadingState from "../../components/LoadingState";
import KpiCard from "../../components/KpiCard";
import BarChart from "../../components/BarChart";
import CampaignTable from "../../components/CampaignTable";
import JobFeed from "../../components/JobFeed";
import ThresholdTable from "../../components/ThresholdTable";
import SendCleanPanel from "../../components/SendCleanPanel";
import RefreshRatesButton from "../../components/RefreshRatesButton";
import { api } from "../../lib/api";

export default function DashboardPage() {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  const [retrying, setRetrying] = useState(false);
  const [providerOpen, setProviderOpen] = useState(false);
  const request = useRef(null);

  const load = useCallback(async () => {
    if (request.current && !request.current.signal.aborted) return;
    const controller = new AbortController();
    request.current = controller;
    setRetrying(true);
    try {
      const next = await api.dashboard({ overview: true, signal: controller.signal });
      if (!controller.signal.aborted) {
        setData(next);
        setError("");
      }
    } catch (e) {
      if (!controller.signal.aborted) setError(e.message);
    } finally {
      if (request.current === controller) {
        request.current = null;
        if (!controller.signal.aborted) setRetrying(false);
      }
    }
  }, []);

  useEffect(() => {
    load();
    const tick = () => { if (document.visibilityState === "visible") load(); };
    const interval = setInterval(tick, 30000);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(interval);
      request.current?.abort();
      document.removeEventListener("visibilitychange", tick);
    };
  }, [load]);

  const updatedAt = data?.totals?.updated_at || null;
  return (
    <AppShell active="/dashboard">
      <div className="page-head">
        <div>
          <h1>Dashboard</h1>
          <p className="sub">
            Campaign performance and sending activity.
          </p>
        </div>
        <div className="actions">
          <RefreshRatesButton updatedAt={updatedAt} onDone={load} />
          <Link className="btn btn-primary" href="/campaigns/new"><Plus size={17} aria-hidden="true" /> New Send</Link>
        </div>
      </div>

      {error && (
        <div className="note n-warn refresh-note" role="alert">
          <span>{data ? "Showing the last loaded dashboard. " : ""}{error}</span>
          <button className="btn btn-secondary btn-sm" disabled={retrying} onClick={load}>Retry</button>
        </div>
      )}
      {!data && !error && <LoadingState label="Loading dashboard…" cards={5} />}
      {data && (
        <div className="stack">
          <div className="grid kpis">
            {data.kpis.map((k) => <KpiCard key={k.label} kpi={k} />)}
          </div>
          <div className="card">
            <div className="card-h">
              <h3 className="heading-inline"><ChartNoAxesColumnIncreasing className="section-heading-icon" size={19} aria-hidden="true" /> Emails sent</h3>
              <span className="hint">Last 7 days</span>
            </div>
            <BarChart data={data.clicks_by_day} unit="emails sent" />
          </div>
          <section className="card section-card" aria-label="Recent sends">
            <div className="card-h">
              <h3 className="heading-inline"><Mail className="section-heading-icon" size={18} aria-hidden="true" /> Recent sends</h3>
              <Link href="/campaigns" className="btn btn-secondary btn-sm">View all sends <ArrowUpRight size={15} aria-hidden="true" /></Link>
            </div>
            <CampaignTable campaigns={data.recent_campaigns} onChanged={load} />
          </section>
          <details className="disclosure dashboard-details">
            <summary>Sending thresholds</summary>
            <div className="d-body"><ThresholdTable thresholds={data.thresholds} /></div>
          </details>
          <details className="disclosure dashboard-details" onToggle={(event) => {
            if (event.currentTarget.open) setProviderOpen(true);
          }}>
            <summary>SendClean connection</summary>
            <div className="d-body">{providerOpen && <SendCleanPanel />}</div>
          </details>
          <details className="disclosure dashboard-details">
            <summary>Recent activity</summary>
            <div className="d-body">
              <JobFeed jobs={data.jobs} />
              <Link className="btn btn-secondary btn-sm" href="/jobs"><Activity size={15} aria-hidden="true" /> View all activity</Link>
            </div>
          </details>
        </div>
      )}
    </AppShell>
  );
}
