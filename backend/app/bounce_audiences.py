"""Persistent audience blocks created by verified SendClean bounces."""
from sqlalchemy import func

from . import models
from .db import stamp

PREFIX = "audience_auto_remove_bounces:"


def lock_audience(db, audience_id):
    return (db.query(models.Audience).filter_by(id=audience_id)
            .execution_options(include_trashed=True).with_for_update().first())


def blocked_query(db, audience_id):
    return db.query(models.AudienceBounceBlock).filter_by(audience_id=audience_id, restored_at="")


def blocked_emails(db, audience_id, emails):
    return {row.email for row in blocked_query(db, audience_id)
            .filter(models.AudienceBounceBlock.email.in_(list(emails))).all()}


def apply_bounce(db, email, xid, reason):
    email = (email or "").strip().lower()
    if "@" not in email or not xid or reason not in ("hard_bounce", "soft_bounce"):
        return
    enabled = db.query(models.Setting.key).filter(
        models.Setting.key.like(PREFIX + "%"), models.Setting.value == "true").all()
    for audience_id in sorted(int(key[len(PREFIX):]) for (key,) in enabled
                              if key[len(PREFIX):].isdigit()):
        audience = lock_audience(db, audience_id)
        if not audience or audience.deleted_at:
            continue
        setting = db.query(models.Setting).filter_by(key=f"{PREFIX}{audience_id}").first()
        if not setting or setting.value != "true":
            continue
        contact_ids = db.query(models.Contact.id).execution_options(include_trashed=True).filter(
            func.lower(models.Contact.email) == email)
        members = db.query(models.AudienceMember).filter(
            models.AudienceMember.audience_id == audience_id,
            models.AudienceMember.contact_id.in_(contact_ids.scalar_subquery()))
        block = db.get(models.AudienceBounceBlock, (audience_id, email))
        if not block and not members.first():
            continue
        if db.get(models.AudienceBounceEvent, (audience_id, email, xid)):
            continue
        db.add(models.AudienceBounceEvent(audience_id=audience_id, email=email, xid=xid))
        if block and not block.restored_at:
            continue
        if not block:
            block = models.AudienceBounceBlock(audience_id=audience_id, email=email)
            db.add(block)
        block.reason, block.blocked_at, block.restored_at = reason, stamp(), ""
        members.delete(synchronize_session=False)
        db.add(models.Job(job_type="warning", title="Bounce removed an audience member",
                          detail=f"{email} · {audience.name} · {reason}", status="done", created_at=stamp()))
