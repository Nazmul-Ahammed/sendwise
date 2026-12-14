"""The provider's delivery verdict, pulled and stored.

SendClean is the only party that knows whether a message was delivered or bounced, and
its webhook has never delivered a single event to this deployment (measured: zero
`sendclean-webhook` rows in `suppressions`, while a direct message lookup immediately
returned `hard_bounce`). So the verdict is pulled instead of waited for.

One row per sent message in `delivery_status`. That row is the source of truth for a
campaign's Delivered / Bounced figures, and a hard bounce also lands in `suppressions` so
the address is never mailed again.
"""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from . import email_provider as ep
from . import models, bounce_audiences
from . import sendclean_client as sc

# A lookup is the provider's slowest call and has been seen to hang; every one is bounded.
LOOKUP_TIMEOUT = 10
WORKERS = 8
# How many messages one run may ask about. A tick runs every 15 minutes, so this is a
# steady drain: large enough to catch up, small enough that a slow provider cannot
# stretch a single pass past the scheduler's patience.
DEFAULT_BUDGET = 200

FINAL = ("delivered", "hard_bounce", "soft_bounce")
BOUNCES = ("hard_bounce", "soft_bounce")
SOFT_BOUNCE_SETTING = "sendclean_soft_bounces"
SOFT_BOUNCE_LIMIT = 3


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _normalise(status):
    """Map the provider's spelling onto ours. Unknown stays unknown, never 'delivered'."""
    s = str(status or "").strip().lower()
    if s in ("delivered", "delivery"):
        return "delivered"
    if s in ("hard_bounce", "hardbounce", "hard-bounce", "bounced"):
        return "hard_bounce"
    if s in ("soft_bounce", "softbounce", "soft-bounce"):
        return "soft_bounce"
    if s in ("queued", "sent", "accepted"):
        return "queued"
    return s or "unknown"


def _pairs(db, campaign):
    """(x_unique_id, email, ref) for every message this campaign actually sent."""
    out = []
    seen = set()

    for r in (campaign.delivery_json or {}).get("recipients") or []:
        xid = (r.get("x_unique_id") or "").strip()
        if xid and xid not in seen:
            seen.add(xid)
            out.append((xid, (r.get("email") or "").strip().lower(), "E1"))

    rows = (db.query(models.SequenceEnrollment)
            .filter(models.SequenceEnrollment.campaign_slug == campaign.slug).all())
    for e in rows:
        candidates = []
        if (e.last_x_unique_id or "").strip():
            candidates.append(((e.last_x_unique_id or "").strip(), e.current_ref or ""))
        for h in (e.history_json or []):
            if isinstance(h, dict) and (h.get("x_unique_id") or "").strip():
                candidates.append((h["x_unique_id"].strip(), h.get("ref") or ""))
        for xid, ref in candidates:
            if xid not in seen:
                seen.add(xid)
                out.append((xid, (e.email or "").strip().lower(), ref))
    return out


def delivery_metrics(sent, delivered, bounced, pending):
    resolved = delivered + bounced

    def pct(count):
        return round(100 * count / resolved, 2) if resolved else None

    return {
        "delivered": delivered, "bounced": bounced, "delivery_pending": pending,
        "delivery_unknown": sent - resolved - pending, "delivery_resolved": resolved,
        "delivery_rate": pct(delivered), "bounce_rate": pct(bounced),
        "delivery_confirmed": bool(resolved),
        "delivery_basis": f"{resolved:,} of {sent:,} messages have confirmed outcomes",
    }


def message_metrics(sent_index, rows, events):
    # Terminal outcomes take priority over pending snapshots and repeated events.
    statuses = {}
    single_message = {}
    for xid, (email, _ref) in sent_index.items():
        if email:
            single_message[email] = xid if email not in single_message else None

    def message_id(record):
        return record.x_unique_id or single_message.get((record.email or "").strip().lower())

    for row in sorted(rows, key=lambda row: row.checked_at or ""):
        xid = message_id(row)
        if xid in sent_index:
            status = _normalise(row.status)
            if status in FINAL or statuses.get(xid) not in FINAL:
                statuses[xid] = status
    for event in events:
        if event.event_type not in FINAL and event.event_type not in ("delivery", "bounce"):
            continue
        status = _normalise(event.event_type)
        if event.event_type == "bounce":
            status = "hard_bounce"
        xid = message_id(event)
        if xid in sent_index and statuses.get(xid) not in FINAL:
            statuses[xid] = status
    values = list(statuses.values())
    return delivery_metrics(len(sent_index), values.count("delivered"),
                            sum(values.count(status) for status in BOUNCES),
                            values.count("queued"))


def _upsert(db, xid, campaign_slug, ref, email, status, raw):
    row = (db.query(models.DeliveryStatus)
           .filter(models.DeliveryStatus.x_unique_id == xid).first())
    if row is None:
        row = models.DeliveryStatus(x_unique_id=xid, campaign_slug=campaign_slug)
        db.add(row)
    if row.status in FINAL and status not in FINAL:
        return row
    row.campaign_slug = campaign_slug
    row.ref = ref or row.ref or ""
    row.email = email or row.email or ""
    if status in (*FINAL, "queued") or row.status != "queued":
        row.status = status
    row.raw_status = str(raw or "")[:120]
    row.checked_at = _now()
    return row


def _suppress_for_bounce(db, email, reason):
    """Never mail this address again, and stop it in every running sequence."""
    if not email:
        return
    row = db.query(models.Suppression).filter(models.Suppression.email == email).first()
    if row is None:
        db.add(models.Suppression(email=email, reason=reason,
                                  created_at=datetime.now(timezone.utc)))
    else:
        # A bounce does not downgrade a deliberate unsubscribe.
        if (row.reason or "") not in ("unsubscribe", "complaint"):
            row.reason = reason
    for enr in (db.query(models.SequenceEnrollment)
                .filter(models.SequenceEnrollment.email == email,
                        models.SequenceEnrollment.status == "active").all()):
        enr.status = "suppressed"


def sync(db, campaign=None, budget=DEFAULT_BUDGET, refresh=False, dry_run=False):
    """Pull the provider's verdict for recent sends and store it.

    `refresh=False` skips messages that already have a final verdict, so a repeated run
    costs nothing. `budget` caps the lookups in one pass.
    """
    creds = ep.credentials(db)
    if not (creds.get("owner_id") and creds.get("token")):
        return {"ok": False, "error": "SendClean credentials are not configured"}

    campaigns = [campaign] if campaign else (
        db.query(models.Campaign)
        .order_by(models.Campaign.id.desc()).all())

    cutoff = (datetime.now(timezone.utc) - timedelta(hours=6)).isoformat(timespec="seconds")
    targets = []
    for c in campaigns:
        previous = {
            row.x_unique_id: row for row in db.query(models.DeliveryStatus)
            .filter(models.DeliveryStatus.campaign_slug == c.slug)
            .order_by(models.DeliveryStatus.checked_at)
        }
        for xid, email, ref in _pairs(db, c):
            row = previous.get(xid)
            checked = (row.checked_at or "") if row else ""
            if not refresh and row and (row.status in FINAL or checked > cutoff):
                continue
            targets.append((checked, c.slug, xid, email, ref))
    untracked = len(targets)
    targets.sort(key=lambda target: target[0])
    targets = [target[1:] for target in targets[:max(1, int(budget))]]

    def ask(item):
        slug, xid, email, ref = item
        try:
            info = sc.get_message_info(creds["owner_id"], creds["token"], xid,
                                       timeout=LOOKUP_TIMEOUT)
            rows = info.get("message_data") or []
            row = rows[0] if rows else {}
            return item, (row.get("status"), row)
        except Exception as exc:  # noqa: BLE001 - one slow message must not stop the pass
            return item, (None, {"__error": str(exc)[:120]})

    counts = {"checked": 0, "delivered": 0, "hard_bounce": 0, "soft_bounce": 0,
              "queued": 0, "unknown": 0, "errors": 0, "suppressed": 0}
    soft_map = {}
    setting = (db.query(models.Setting)
               .filter(models.Setting.key == SOFT_BOUNCE_SETTING).first())
    if setting and setting.value:
        try:
            soft_map = json.loads(setting.value)
        except ValueError:
            soft_map = {}

    if targets:
        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            for item, (raw_status, _row) in pool.map(ask, targets):
                slug, xid, email, ref = item
                if raw_status is None:
                    counts["errors"] += 1
                status = _normalise(raw_status)
                counts["checked"] += 1
                counts[status] = counts.get(status, 0) + 1
                if dry_run:
                    continue
                previous_status = (db.query(models.DeliveryStatus.status)
                                   .filter(models.DeliveryStatus.x_unique_id == xid)
                                   .order_by(models.DeliveryStatus.checked_at.desc()).first())
                _upsert(db, xid, slug, ref, email, status, raw_status)
                if previous_status and previous_status[0] == status:
                    continue
                if status in BOUNCES:
                    bounce_audiences.apply_bounce(db, email, xid, status)
                if status == "hard_bounce":
                    _suppress_for_bounce(db, email, "hard_bounce")
                    counts["suppressed"] += 1
                elif status == "soft_bounce":
                    soft_map[email] = soft_map.get(email, 0) + 1
                    if soft_map[email] >= SOFT_BOUNCE_LIMIT:
                        _suppress_for_bounce(db, email, "soft_bounce")
                        counts["suppressed"] += 1
        if not dry_run:
            if setting is None:
                db.add(models.Setting(key=SOFT_BOUNCE_SETTING, value=json.dumps(soft_map)))
            else:
                setting.value = json.dumps(soft_map)
            db.commit()

    counts.update({"ok": True, "campaigns": len(campaigns), "untracked": untracked,
                   "budget": budget, "measured_at": _now()})
    return counts


def summary(db, campaign_slug, rows=None):
    """Delivered / bounced as the provider reported them for one campaign."""
    if rows is None:
        rows = (db.query(models.DeliveryStatus)
                .filter(models.DeliveryStatus.campaign_slug == campaign_slug).all())
    out = {"delivered": 0, "hard_bounce": 0, "soft_bounce": 0, "queued": 0,
           "unknown": 0, "measured": len(rows), "measured_at": ""}
    latest = ""
    for r in rows:
        key = r.status if r.status in out else "unknown"
        out[key] = out.get(key, 0) + 1
        if (r.checked_at or "") > latest:
            latest = r.checked_at
    out["bounced"] = out["hard_bounce"] + out["soft_bounce"]
    out["measured_at"] = latest
    return out
