"""Engagement for the recipients of emails sent on one local calendar date."""
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import String, cast, exists, func, text

from . import models


def _local_day(value, tz):
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return (moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)).astimezone(tz).date()


def _history_rows(db, lower, upper):
    e = models.SequenceEnrollment
    history = db.query(e.campaign_slug, e.email, e.history_json)
    if db.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import JSONB

        # Expand the JSON on the DB host and return only steps near the selected day.
        # ISO timestamps in the older records can have different offsets.
        yield from db.execute(text("""
            SELECT e.campaign_slug, e.email, step->>'ref', step->>'x_unique_id', step->>'sent_at'
            FROM sequence_enrollments e
            CROSS JOIN LATERAL jsonb_array_elements(
                CASE WHEN jsonb_typeof(e.history_json::jsonb) = 'array'
                     THEN e.history_json::jsonb ELSE '[]'::jsonb END
            ) AS steps(step)
            WHERE step->>'sent_at' >= :lower AND step->>'sent_at' < :upper
        """), {"lower": lower, "upper": upper})
        # Some older rows store the JSON array as a JSON string.
        history = history.filter(func.jsonb_typeof(cast(e.history_json, JSONB)) == "string")

    for slug, email, steps in history:
        if isinstance(steps, str):
            try:
                steps = json.loads(steps)
            except ValueError:
                continue
        if isinstance(steps, list):
            for step in steps:
                if isinstance(step, dict):
                    yield slug, email, step.get("ref"), step.get("x_unique_id"), step.get("sent_at")


def engagement_for_date(db, day, tz, targets):
    # Widen the DB window by a day on both sides for historical UTC and offset
    # strings. The exact local-date check is applied after parsing each record.
    lower = (day - timedelta(days=1)).isoformat()
    upper = (day + timedelta(days=2)).isoformat()
    cohorts = defaultdict(lambda: defaultdict(dict))

    def include(slug, ref, email, xid, sent_at):
        if _local_day(sent_at, tz) != day or not email:
            return
        key = email.strip().lower()
        if not key:
            return
        ids = cohorts[slug][str(ref or "E1").upper()].setdefault(key, set())
        if xid:
            ids.add(xid)

    for slug, email, ref, xid, sent_at in _history_rows(db, lower, upper):
        include(slug, ref, email, xid, sent_at)

    s, e, c = models.SendRecord, models.SequenceEnrollment, models.Campaign
    # Sequence history has the successful step timestamp even when a ledger row
    # was first created by a failed attempt. Retain standalone ledger-only sends.
    has_history = exists().where(
        e.campaign_slug == s.campaign_slug, e.email == s.email,
        cast(e.history_json, String).notin_(("[]", "null", '""', '"[]"')),
    )
    for slug, ref, email, xid, sent_at in db.query(
        s.campaign_slug, s.ref, s.email, s.x_unique_id, s.first_sent_at,
    ).filter(s.status == "sent", s.first_sent_at >= lower, s.first_sent_at < upper, ~has_history):
        include(slug, ref, email, xid, sent_at)

    # Older one-off sends can pre-date the ledger. Date-filter their batch receipt
    # before loading it, and deduplicate against the newer ledger by email + step.
    for slug, delivery in db.query(c.slug, c.delivery_json).filter(
        c.delivery_json["sent_at"].as_string() >= lower,
        c.delivery_json["sent_at"].as_string() < upper,
    ):
        for row in (delivery or {}).get("recipients") or []:
            if isinstance(row, dict):
                include(slug, "E1", row.get("email"), row.get("x_unique_id"), delivery.get("sent_at"))

    campaigns = list(db.query(c.slug, c.title, c.product, c.emails_json)
                     .filter(c.slug.in_(cohorts)).order_by(c.title, c.slug))
    xids = sorted({xid for slug, *_ in campaigns for step in cohorts[slug].values()
                   for ids in step.values() for xid in ids})
    event = models.EngagementEvent
    opens, clicks = set(), set()
    for start in range(0, len(xids), 500):
        query = db.query(event.x_unique_id, event.email, event.event_type, event.is_machine)
        for xid, email, event_type, machine in query.filter(
            event.x_unique_id.in_(xids[start:start + 500]),
            event.event_type.in_(("open", "click")),
        ).distinct():
            key = (xid, str(email or "").strip().lower())
            if event_type == "open" and not machine:
                opens.add(key)
            elif event_type == "click":
                clicks.add(key)

    tmap = {t["stage"]: t for t in targets}
    max_stage = max(tmap, default=1)

    def pct(numerator, denominator):
        return round(numerator * 100 / denominator, 2) if denominator else None

    def achievement(actual, expected):
        return min(100, round(actual / expected * 100)) if expected else None

    def ref_order(ref):
        match = re.fullmatch(r"E(\d+)", ref)
        return (int(match[1]), "") if match else (float("inf"), ref)

    output = []
    for slug, title, product, configured in campaigns:
        meta = {str(row.get("ref") or f"E{i}").upper(): (i, row)
                for i, row in enumerate(configured or [], 1)}
        steps = []
        sum_sent = sum_opens = sum_clicks = 0
        measurable = False
        open_expected = click_expected = open_achieved = click_achieved = 0
        for ref in sorted(meta.keys() | cohorts[slug].keys(), key=ref_order):
            i, row = meta.get(ref, (ref_order(ref)[0], {}))
            try:
                stage = int(row.get("journey_phase") or row.get("stage") or i)
            except (ValueError, TypeError, OverflowError):
                stage = 1
            target = tmap.get(max(1, min(stage, max_stage)), {})
            recipients = cohorts[slug].get(ref, {})
            n = len(recipients)
            can_measure = any(recipients.values())
            opened = sum(any((xid, email) in opens for xid in ids) for email, ids in recipients.items())
            clicked = sum(any((xid, email) in clicks for xid in ids) for email, ids in recipients.items())
            open_floor, click_floor = target.get("open_min"), target.get("click_min")
            expected_opens = n * open_floor / 100 if can_measure and open_floor else 0
            expected_clicks = n * click_floor / 100 if can_measure and click_floor else 0
            steps.append({
                "ref": ref, "date": day.isoformat() if n else None, "sent": n,
                "open_rate": pct(opened, n) if can_measure else None,
                "click_rate": pct(clicked, n) if can_measure else None,
                "achievement_open": achievement(opened, expected_opens),
                "achievement_click": achievement(clicked, expected_clicks),
                "target_open": open_floor, "target_click": click_floor,
            })
            measurable |= can_measure
            sum_sent += n
            sum_opens += opened
            sum_clicks += clicked
            if expected_opens:
                open_expected += expected_opens
                open_achieved += opened
            if expected_clicks:
                click_expected += expected_clicks
                click_achieved += clicked
        output.append({
            "slug": slug, "campaign": title or slug, "product": product or "",
            "date": day.isoformat(), "sent": sum_sent,
            "open_rate": pct(sum_opens, sum_sent) if measurable else None,
            "click_rate": pct(sum_clicks, sum_sent) if measurable else None,
            "achievement_open": achievement(open_achieved, open_expected),
            "achievement_click": achievement(click_achieved, click_expected),
            "emails": steps,
        })
    return {"date": day.isoformat(), "timezone": str(tz), "campaigns": output}
