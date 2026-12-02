"use client";

import { Fragment, useEffect, useRef, useState } from "react";
import { api } from "../lib/api";

function dhakaToday() {
  const parts = new Intl.DateTimeFormat("en", {
    timeZone: "Asia/Dhaka", year: "numeric", month: "2-digit", day: "2-digit",
  }).formatToParts(new Date());
  const values = Object.fromEntries(parts.map(({ type, value }) => [type, value]));
  return `${values.year}-${values.month}-${values.day}`;
}

const percent = (value) => value == null ? "-" : `${value}%`;

function Achievement({ value, target }) {
  if (value == null) return "-";
  const color = value >= 100 ? "var(--success)" : value >= 80 ? "var(--warning)" : "var(--danger)";
  return <b style={{ color }} title={target == null ? undefined : `Stage target floor ${target}%`}>{percent(value)}</b>;
}

function MetricCells({ row }) {
  return (
    <>
      <td className="mono num-cell">{percent(row.open_rate)}</td>
      <td className="mono num-cell">{percent(row.click_rate)}</td>
      <td className="num-cell"><Achievement value={row.achievement_open} target={row.target_open} /></td>
      <td className="num-cell"><Achievement value={row.achievement_click} target={row.target_click} /></td>
    </>
  );
}

export default function DatedCampaignEngagement() {
  const [today, setToday] = useState("");
  const [report, setReport] = useState(null);
  const [open, setOpen] = useState(new Set());
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const request = useRef(null);

  useEffect(() => {
    setToday(dhakaToday());
    return () => request.current?.abort();
  }, []);

  async function generate(event) {
    event.preventDefault();
    const date = new FormData(event.currentTarget).get("send_date");
    if (!date) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError("");
    try {
      const result = await api.datedCampaignEngagement(date, controller.signal);
      if (controller.signal.aborted) return;
      setReport(result);
      setOpen(new Set());
    } catch (err) {
      if (!controller.signal.aborted) setError(err.message);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  function toggle(slug) {
    setOpen((previous) => {
      const next = new Set(previous);
      if (next.has(slug)) next.delete(slug);
      else next.add(slug);
      return next;
    });
  }

  return (
    <section className="card mt" aria-labelledby="dated-campaign-report">
      <div className="card-h">
        <h3 id="dated-campaign-report">Campaign engagement by send date</h3>
      </div>
      <form className="inline" onSubmit={generate}>
        <label className="inline">
          <span>Email send date</span>
          {today && <input className="input" style={{ width: "auto" }} type="date" name="send_date"
            defaultValue={today} min="2000-01-01" max={today} required />}
        </label>
        <button className="btn btn-primary" type="submit" disabled={!today || loading}>
          {loading ? "Generating…" : "Generate report"}
        </button>
      </form>
      <p className="hint mt8">
        Send date uses Dhaka time. Rates include engagement recorded so far for emails sent that day.
        Open rate excludes detected automated opens.
        Achievement compares the rate with the stage target minimum. Campaign totals are weighted by emails sent.
      </p>
      {error && <div className="note n-warn" role="alert">{error}</div>}
      {loading && <div className="loading" role="status"><span className="spinner" /> Loading engagement…</div>}
      {report && <>
        <div className="hint mt8" aria-live="polite">
          {report.date} · {report.campaigns.length} campaign(s)
        </div>
        {!report.campaigns.length ? (
          <div className="note n-info">No sends were recorded for this date.</div>
        ) : (
          <div className="table-wrap mt8">
            <table className="t">
              <thead>
                <tr>
                  <th>Campaign / Email</th><th>Product</th><th>Email Send Date</th>
                  <th className="num-cell">Open Rate</th><th className="num-cell">Click Rate</th>
                  <th className="num-cell">Ach. Open</th><th className="num-cell">Ach. Click</th>
                </tr>
              </thead>
              <tbody>
                {report.campaigns.map((campaign) => {
                  const expanded = open.has(campaign.slug);
                  return (
                    <Fragment key={campaign.slug}>
                      <tr className="dated-campaign-parent">
                        <th scope="row">
                          <button type="button" className="dated-campaign-toggle" aria-expanded={expanded}
                            onClick={() => toggle(campaign.slug)}>
                            <span aria-hidden="true">{expanded ? "▾" : "▸"}</span>
                            <span>{campaign.campaign}</span>
                          </button>
                          <span className="hint dated-campaign-count">{campaign.sent.toLocaleString()} sent</span>
                        </th>
                        <td>{campaign.product || "-"}</td>
                        <td className="mono">{campaign.date}</td>
                        <MetricCells row={campaign} />
                      </tr>
                      {expanded && campaign.emails.map((email) => (
                        <tr className="dated-campaign-child" key={email.ref}>
                          <th scope="row" className="mono">{email.ref}</th>
                          <td>{campaign.product || "-"}</td>
                          <td className="mono">
                            {email.date || "-"}
                            <div className="hint">{email.sent ? `${email.sent.toLocaleString()} sent` : "No sends on this date"}</div>
                          </td>
                          <MetricCells row={email} />
                        </tr>
                      ))}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </>}
    </section>
  );
}
