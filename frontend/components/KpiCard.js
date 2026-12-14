import { Activity, CircleAlert, CircleCheck, Clock3, Eye, Info, MailCheck, MousePointer2, Send } from "lucide-react";

const SIGNALS = { delivery: MailCheck, bounce: CircleAlert, open: Eye, clicks: MousePointer2, unsub: Send };
const FLAGS = {
  pass: { cls: "f-pass", label: "Pass", tone: "ok", Icon: CircleCheck },
  warn: { cls: "f-warn", label: "Watch", tone: "warn", Icon: CircleAlert },
  fail: { cls: "f-block", label: "Block", tone: "bad", Icon: CircleAlert },
  info: { cls: "f-info", label: "Info", tone: "info", Icon: Info },
  pending: { cls: "f-pending", label: "Pending", tone: "pending", Icon: Clock3 },
};

export default function KpiCard({ kpi, icon }) {
  const Icon = icon || SIGNALS[kpi.icon] || Activity;
  const f = FLAGS[kpi.status];
  return (
    <div className={"kpi " + (f?.tone || "")}>
      <div className="metric-heading">
        <span className="metric-icon"><Icon aria-hidden="true" /></span>
        <div className="k-label">{kpi.label}</div>
      </div>
      <div className="k-value">{kpi.value}</div>
      {kpi.sub && <div className="k-sub">{kpi.sub}</div>}
      {f && <span className={"k-flag " + f.cls}><f.Icon size={12} aria-hidden="true" />{f.label}</span>}
    </div>
  );
}
