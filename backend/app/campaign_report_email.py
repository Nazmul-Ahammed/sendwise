"""Render the selected engagement report for email and as a portable HTML file."""

from html import escape


def _table(columns, rows, *, summary=False):
    background = "#eef2ff" if summary else "#f6f8fc"
    cells = 'padding:7px 8px;border-bottom:1px solid #e2e8f0;overflow-wrap:anywhere'
    headers = "".join(
        f'<th scope="col" bgcolor="{background}" style="{cells};text-align:left;color:#39366d">{escape(name)}</th>'
        for name in columns
    )
    body = "".join(
        '<tr>' + "".join(f'<td style="{cells}">{escape(value)}</td>' for value in row.cells) + '</tr>'
        for row in rows
    )
    return (
        '<table class="report-data" width="100%" cellpadding="0" cellspacing="0" '
        'style="width:100%;border-collapse:collapse;font-size:12px;color:#192340;line-height:1.5">'
        f'<thead><tr>{headers}</tr></thead><tbody>{body}</tbody></table>'
    )


def render_campaign_report(subject, period, columns, rows, *, for_email=False, summaries_only=False):
    campaign_column = columns.index("Campaign / Email") if "Campaign / Email" in columns else None
    groups = {}
    legacy_group = -1
    legacy_title = None
    for row in rows:
        if row.group is not None:
            key = ("explicit", row.group)
        else:
            title = None
            if campaign_column is not None:
                cell = row.cells[campaign_column]
                title = cell if row.summary else cell.rpartition(" / ")[0]
            if row.summary or title != legacy_title:
                legacy_group += 1
            legacy_title = title
            key = ("legacy", legacy_group)
        groups.setdefault(key, []).append(row)

    cards = []
    for group in groups.values():
        summaries = [row for row in group if row.summary]
        steps = [row for row in group if not row.summary]
        heading = ""
        details = ""
        if summaries:
            heading = _table(columns, summaries, summary=True)
        if steps and not summaries_only:
            label = f"Email details ({len(steps)})"
            if not summaries and campaign_column is not None:
                campaign = steps[0].cells[campaign_column].rpartition(" / ")[0]
                if campaign:
                    label = f"{campaign} · {label}"
            details = (
                '<details style="margin:0"><summary style="padding:11px 12px;color:#4338ca;'
                'font-weight:bold;font-size:13px;cursor:pointer">'
                f'{escape(label)}</summary>{_table(columns, steps)}</details>'
            )
        if heading or details:
            cards.append(
                '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
                'style="width:100%;margin:0 0 14px;border:1px solid #dce4f1;border-radius:10px;'
                'background:#ffffff"><tr><td>'
                f'{heading}{details}</td></tr></table>'
            )

    note = ""
    if for_email:
        message = (
            "Open the attached HTML report in a browser to expand or collapse each campaign."
            if not summaries_only else
            "The attached HTML report contains all selected rows. Open it in a browser to view and expand the details."
        )
        note = f'<p style="margin:0 0 16px;color:#485675;font-size:13px;line-height:1.5">{message}</p>'

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(subject)}</title>
<style>
.report-data tbody tr:nth-child(even) {{ background: #f8faff; }}
.report-data th:nth-child(n+4), .report-data td:nth-child(n+4) {{ font-variant-numeric: tabular-nums; }}
@media screen and (max-width: 600px) {{
  .report-data th, .report-data td {{ padding: 6px 4px !important; font-size: 10px !important; }}
}}
</style>
</head><body style="margin:0;background:#eff3fa;font-family:Arial,sans-serif">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" bgcolor="#eff3fa">
<tr><td align="center" style="padding:12px 8px">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:780px;width:100%">
<tr><td bgcolor="#20294f" style="padding:17px 20px;color:#ffffff;border-radius:12px">
<p style="margin:0 0 5px;color:#c7d2fe;font-size:12px;font-weight:bold">SENDWISE</p>
<h1 style="margin:0 0 7px;font-size:24px;line-height:1.2">Campaign engagement</h1>
<p style="margin:0;font-size:13px;color:#e2e8ff">{escape(period)} &middot; Send date in Dhaka time</p>
</td></tr>
<tr><td style="padding-top:14px">{note}{''.join(cards)}</td></tr>
</table></td></tr></table></body></html>"""
