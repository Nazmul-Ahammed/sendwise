"use client";

import { CalendarRange, Columns3, Download, ListFilter, Mail } from "lucide-react";
import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";

const columns = [
  ["campaign", "Campaign / Email"], ["product", "Product"], ["date", "Email Send Date"],
  ["sent", "Sent"], ["open_rate", "Open Rate"], ["click_rate", "Click Rate"],
  ["achievement_open", "Ach. Open"], ["achievement_click", "Ach. Click"],
];
const dateFormat = new Intl.DateTimeFormat("en-GB", {
  timeZone: "UTC", day: "2-digit", month: "short", year: "numeric",
});
const dateText = (date) => dateFormat.format(new Date(date));
const periodText = (start, end) => start === end ? dateText(start) : dateText(start) + " to " + dateText(end);
const summaryId = (campaign) => JSON.stringify([campaign.slug]);
const stepId = (campaign, step) => JSON.stringify([campaign.slug, step.date, step.ref]);
const rate = (value, sent) => Math.round(value * 10000 / sent) / 100;
const achievement = (value, target) => target ? Math.min(100, Math.round(value * 100 / target)) : null;

function summarize(campaign, steps) {
  const sent = steps.reduce((sum, row) => sum + row.sent, 0);
  const measured = steps.some((row) => row.open_rate != null || row.click_rate != null);
  const total = (key) => steps.reduce((sum, row) => sum + row[key], 0);
  const achieved = (count, expected) => achievement(
    steps.reduce((sum, row) => sum + (row[expected] ? row[count] : 0), 0), total(expected),
  );
  return {
    ...campaign, sent, date: steps[0].date, last_date: steps.at(-1).date,
    open_rate: measured ? rate(total("opened"), sent) : null,
    click_rate: measured ? rate(total("clicked"), sent) : null,
    achievement_open: achieved("opened", "expected_opens"),
    achievement_click: achieved("clicked", "expected_clicks"),
  };
}

function cellText(row, key) {
  if (key === "date") return periodText(row.date, row.last_date || row.date);
  if (key === "sent") return row.sent.toLocaleString("en-US");
  if (key === "campaign" || key === "product") return row[key] || "-";
  return row[key] == null ? "-" : row[key] + "%";
}

function csvCell(value) {
  const safe = value !== "-" && /^[\s]*[=+\-@\t\r\n]/.test(value) ? "'" + value : value;
  return '"' + safe.replaceAll('"', '""') + '"';
}

function DataCells({ row, visibleColumns }) {
  return visibleColumns.map(([key], index) => {
    const numeric = columns.findIndex(([id]) => id === key) >= 3;
    const text = cellText(row, key);
    let content = text;
    if (key === "sent") content = <span className="dated-sent">{text}</span>;
    if (key.startsWith("achievement_") && row[key] != null) {
      const tone = row[key] >= 100 ? "met" : row[key] >= 80 ? "near" : "below";
      content = <span className={"dated-achievement " + tone}>{text}</span>;
    }
    if (index === 0 && key === "campaign") return <th scope="row" key={key}>{content}</th>;
    return <td key={key} className={numeric ? "num-cell" : undefined}>{content}</td>;
  });
}

export default function DatedCampaignEngagement({ recipients }) {
  const [today, setToday] = useState("");
  const [report, setReport] = useState(null);
  const [expanded, setExpanded] = useState(new Set());
  const [hidden, setHidden] = useState(new Set());
  const [hiddenColumns, setHiddenColumns] = useState(new Set());
  const [panel, setPanel] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [emailResult, setEmailResult] = useState(null);
  const request = useRef(null);

  useEffect(() => {
    const formatter = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Dhaka" });
    setToday(formatter.format(new Date()));
    return () => request.current?.abort();
  }, []);

  const visibleColumns = columns.filter(([key]) => !hiddenColumns.has(key));
  const groups = useMemo(() => (report?.campaigns || []).flatMap((campaign) => {
    const steps = campaign.emails.filter((step) => !hidden.has(stepId(campaign, step)));
    if (!steps.length) return [];
    const summary = hidden.has(summaryId(campaign)) ? null : summarize(campaign, steps);
    return [{
      key: campaign.slug, summary,
      rows: steps.map((step) => ({
        ...step, id: stepId(campaign, step),
        campaign: campaign.campaign + " / " + step.ref, product: campaign.product,
      })),
    }];
  }), [report, hidden]);

  const stepCount = groups.reduce((sum, group) => sum + group.rows.length, 0);
  const sentCount = groups.reduce((sum, group) => sum + group.rows.reduce((n, row) => n + row.sent, 0), 0);
  const rowCount = stepCount + groups.filter((group) => group.summary).length;

  async function generate(event) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const from = values.get("from_date");
    const to = values.get("to_date");
    if (from > to) {
      setError("From date must be on or before To date.");
      return;
    }
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true);
    setError("");
    try {
      const result = await api.datedCampaignEngagement(from, to, controller.signal);
      if (controller.signal.aborted) return;
      setReport(result);
      setExpanded(new Set());
      setHidden(new Set());
      setPanel("");
      setEmailResult(null);
    } catch (err) {
      if (!controller.signal.aborted) setError(err.message);
    } finally {
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  function toggleItem(setter, id) {
    setter((previous) => {
      const next = new Set(previous);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  function setGroup(campaign, include) {
    setHidden((previous) => {
      const next = new Set(previous);
      for (const id of [summaryId(campaign), ...campaign.emails.map((step) => stepId(campaign, step))]) {
        if (include) next.delete(id);
        else next.add(id);
      }
      return next;
    });
  }

  function tableSnapshot() {
    return {
      columns: visibleColumns.map(([, label]) => label),
      rows: groups.flatMap(({ summary, rows }, group) => [
        ...(summary ? [{ group, summary: true, cells: visibleColumns.map(([key]) => cellText(summary, key)) }] : []),
        ...rows.map((row) => ({ group, summary: false, cells: visibleColumns.map(([key]) => cellText(row, key)) })),
      ]),
    };
  }

  function exportCsv() {
    const snapshot = tableSnapshot();
    const csv = [snapshot.columns, ...snapshot.rows.map((row) => row.cells)]
      .map((row) => row.map(csvCell).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\uFEFF", csv], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "sendwise-engagement-" + report.from_date + "_" + report.to_date + ".csv";
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  async function sendEmail(event) {
    event.preventDefault();
    const to = new FormData(event.currentTarget).get("recipients").split(/[,;\s]+/).filter(Boolean);
    if (!to.length || sending || !rowCount) return;
    setSending(true);
    setEmailResult(null);
    try {
      const result = await api.emailDatedCampaignEngagement({
        ...tableSnapshot(), from_date: report.from_date, to_date: report.to_date, to,
      });
      setEmailResult(result);
    } catch (err) {
      setEmailResult({ delivered: false, error: err.message });
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="card mt dated-report" aria-labelledby="dated-campaign-report" aria-busy={loading}>
      <div className="dated-heading">
        <div>
          <h3 id="dated-campaign-report">Campaign engagement by send date</h3>
          <p>Compare campaign performance and drill into the emails sent in your selected period.</p>
        </div>
        <span>Asia/Dhaka</span>
      </div>

      <form className="dated-filters" onSubmit={generate}>
        {["From date", "To date"].map((label, index) => (
          <label key={label}>
            <span>{label}</span>
            {today && <input className="input" type="date" name={index ? "to_date" : "from_date"}
              defaultValue={today} min="2000-01-01" max={today} required />}
          </label>
        ))}
        <button className="btn btn-primary" type="submit" disabled={!today || loading || sending}>
          <CalendarRange size={16} aria-hidden="true" /> {loading ? "Generating…" : "Generate report"}
        </button>
      </form>
      {error && <div className="note n-warn" role="alert">{error}</div>}
      {loading && <div className="loading" role="status"><span className="spinner" /> Loading engagement…</div>}

      {report && <div className="dated-results">
        <div className="dated-summary" aria-live="polite">
          <div><span>Email send period</span><strong>{periodText(report.from_date, report.to_date)}</strong></div>
          <div><span>Selected campaigns</span><strong>{groups.length.toLocaleString()}</strong></div>
          <div><span>Selected sends</span><strong>{sentCount.toLocaleString()}</strong></div>
        </div>

        {report.campaigns.length > 0 && <>
          <div className="dated-toolbar">
            <div>
              <button className="btn" type="button" aria-expanded={panel === "rows"} disabled={sending}
                onClick={() => setPanel(panel === "rows" ? "" : "rows")}><ListFilter size={14} aria-hidden="true" /> Rows</button>
              <button className="btn" type="button" aria-expanded={panel === "columns"} disabled={sending}
                onClick={() => setPanel(panel === "columns" ? "" : "columns")}><Columns3 size={14} aria-hidden="true" /> Columns</button>
              <span className="hint">{rowCount} selected rows · {visibleColumns.length} columns</span>
            </div>
            <div>
              <button className="btn" type="button" onClick={exportCsv} disabled={!rowCount || loading}><Download size={15} aria-hidden="true" /> Export CSV</button>
              <button className="btn btn-primary" type="button" aria-expanded={panel === "email"}
                disabled={!rowCount || loading || sending}
                onClick={() => { setPanel(panel === "email" ? "" : "email"); setEmailResult(null); }}>
                <Mail size={15} aria-hidden="true" /> Email report
              </button>
            </div>
          </div>

          {panel === "columns" && <fieldset className="dated-options">
            <legend>Columns to include</legend>
            <div className="dated-column-options">
              {columns.map(([key, title]) => (
                <label key={key}>
                  <input type="checkbox" checked={!hiddenColumns.has(key)}
                    disabled={visibleColumns.length === 1 && !hiddenColumns.has(key)}
                    onChange={() => toggleItem(setHiddenColumns, key)} /> {title}
                </label>
              ))}
            </div>
            <button type="button" className="btn" onClick={() => setHiddenColumns(new Set())}>Restore all columns</button>
          </fieldset>}

          {panel === "rows" && <fieldset className="dated-options">
            <legend>Rows to include</legend>
            <p className="hint">Choose campaigns or open a campaign here to choose individual emails and its summary row.</p>
            <div className="dated-row-options">
              {report.campaigns.map((campaign) => {
                const excluded = campaign.emails.filter((step) => hidden.has(stepId(campaign, step))).length;
                return <div className="dated-row-group" key={campaign.slug}>
                  <details>
                    <summary>{campaign.campaign} <span className="hint">{campaign.emails.length - excluded} / {campaign.emails.length} emails</span></summary>
                    <label><input type="checkbox" checked={!hidden.has(summaryId(campaign))}
                      onChange={() => toggleItem(setHidden, summaryId(campaign))} /> Campaign summary</label>
                    {campaign.emails.map((step) => {
                      const id = stepId(campaign, step);
                      return <label key={id}><input type="checkbox" checked={!hidden.has(id)}
                        onChange={() => toggleItem(setHidden, id)} /> {step.ref} · {dateText(step.date)} · {step.sent.toLocaleString()} sent</label>;
                    })}
                  </details>
                  <button className="btn" type="button" onClick={() => setGroup(campaign, excluded === campaign.emails.length)}>
                    {excluded === campaign.emails.length ? "Include campaign" : "Exclude campaign"}
                  </button>
                </div>;
              })}
            </div>
            <button type="button" className="btn" onClick={() => setHidden(new Set())}>Restore all rows</button>
          </fieldset>}

          {panel === "email" && <form className="dated-options dated-email" onSubmit={sendEmail}>
            <label><span>Report recipients</span>
              <input className="input" name="recipients" defaultValue={(recipients || []).join(", ")}
                placeholder="name@example.com" disabled={sending} required />
            </label>
            <button type="submit" className="btn btn-primary" disabled={sending || !rowCount}>
              {sending ? "Sending…" : "Send selected report"}
            </button>
            <p className="hint">The email includes the {rowCount} selected rows and {visibleColumns.length} columns below, with an expandable HTML copy attached.</p>
            {emailResult && <div className={"note " + (emailResult.error ? "n-warn" : "n-info")} role="status">
              {emailResult.delivered ? "Report email submitted. " : "Report email could not be sent. "}
              {emailResult.error}
            </div>}
          </form>}
        </>}

        {rowCount ? <>
          <div className="dated-table-wrap" role="region" aria-label="Campaign engagement table" tabIndex={0}>
            <table className="dated-table">
              <thead><tr>
                <th scope="col" aria-label="Expand campaign" className="dated-expand" />
                {visibleColumns.map(([key, label]) =>
                  <th key={key} scope="col" className={columns.findIndex(([id]) => id === key) >= 3 ? "num-cell" : undefined}>{label}</th>)}
              </tr></thead>
              <tbody>{groups.map(({ key, summary, rows }) => {
                const opened = expanded.has(key);
                return <Fragment key={key}>
                  {summary && <tr className="dated-campaign-parent">
                    <td className="dated-expand">
                      <button type="button" className="dated-campaign-toggle" aria-expanded={opened}
                        aria-label={(opened ? "Collapse " : "Expand ") + summary.campaign}
                        onClick={() => toggleItem(setExpanded, key)}>{opened ? "▾" : "▸"}</button>
                    </td>
                    <DataCells row={summary} visibleColumns={visibleColumns} />
                  </tr>}
                  {(opened || !summary) && rows.map((row) => <tr className="dated-campaign-child" key={row.id}>
                    <td className="dated-expand" aria-hidden="true">↳</td>
                    <DataCells row={row} visibleColumns={visibleColumns} />
                  </tr>)}
                </Fragment>;
              })}</tbody>
            </table>
          </div>
          <p className="hint dated-footnote">Only email steps with recorded sends appear. Selected emails stay in the CSV and email when collapsed.
            Open rate excludes detected automated opens. Achievement is measured against the stage target.</p>
        </> : <div className="note n-info">
          {report.campaigns.length ? "All rows are excluded. Use Rows to restore them." : "No sends were recorded in this period."}
        </div>}
      </div>}
    </section>
  );
}
