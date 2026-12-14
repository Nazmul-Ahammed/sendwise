from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import bounce_audiences, copy_engine, custom_email, delivery_sync, models, routes
from app.audience_routes import (BouncePreference, BounceRestore, ContactsIn, add_audience_contacts,
                                 restore_audience_bounce, set_audience_bounce_protection)


@pytest.fixture
def db():
    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


def test_first_bounce_filters_import_and_restore_stays_protected_against_replay(db):
    email = "bounce@example.test"
    person = models.Contact(email=email)
    main = models.Audience(name="Main")
    other = models.Audience(name="Other")
    db.add_all([person, main, other])
    db.flush()
    db.add_all([models.AudienceMember(audience_id=a.id, contact_id=person.id) for a in (main, other)])
    db.commit()
    bounce_audiences.apply_bounce(db, email, "off-event", "hard_bounce")
    assert db.query(models.AudienceMember).count() == 2
    set_audience_bounce_protection(main.id, BouncePreference(enabled=True), db)
    bounce_audiences.apply_bounce(db, email.upper(), "soft-1", "soft_bounce")
    db.commit()
    assert db.query(models.AudienceMember).one().audience_id == other.id
    assert db.query(models.Contact).one().email == email

    set_audience_bounce_protection(main.id, BouncePreference(enabled=False), db)
    with patch("app.email_validator.validate_many", return_value=[]):
        result = add_audience_contacts(main.id, ContactsIn(emails=[email, "new@example.test"]), db)
    assert result["bounce_blocked"] == [email]
    assert result["added"] == 1
    restore_audience_bounce(main.id, BounceRestore(email=email), db, SimpleNamespace(email="admin@example.test"))
    set_audience_bounce_protection(main.id, BouncePreference(enabled=True), db)
    with patch("app.email_validator.validate_many", return_value=[]):
        add_audience_contacts(main.id, ContactsIn(emails=[email]), db)
    bounce_audiences.apply_bounce(db, email, "soft-1", "soft_bounce")
    db.commit()
    assert db.query(models.AudienceMember).filter_by(audience_id=main.id, contact_id=person.id).first()
    bounce_audiences.apply_bounce(db, email, "soft-2", "soft_bounce")
    db.commit()
    assert not db.query(models.AudienceMember).filter_by(audience_id=main.id, contact_id=person.id).first()


def test_sync_calls_protection_on_first_soft_bounce(db):
    email = "bob@example.test"
    person = models.Contact(email=email)
    audience = models.Audience(name="Main")
    campaign = models.Campaign(slug="demo", title="Demo",
                               delivery_json={"recipients": [{"email": email, "x_unique_id": "xid"}]})
    db.add_all([person, audience, campaign])
    db.flush()
    db.add(models.AudienceMember(audience_id=audience.id, contact_id=person.id))
    db.commit()
    set_audience_bounce_protection(audience.id, BouncePreference(enabled=True), db)
    with patch("app.delivery_sync.ep.credentials", return_value={"owner_id": "x", "token": "x"}), patch(
        "app.delivery_sync.sc.get_message_info", return_value={"message_data": [{"status": "soft_bounce"}]}
    ):
        result = delivery_sync.sync(db, campaign=campaign)
    assert result["soft_bounce"] == 1
    assert db.query(models.AudienceMember).count() == 0
    assert db.query(models.AudienceBounceBlock).one().email == email


@pytest.mark.parametrize("product", ["Managerium", "PeopleDesk", "PrimeVAT", "TrackForce",
                                    "Travilo", "Turbo Add-ons", "Turbo Guard"])
@pytest.mark.parametrize("language", ["en", "bn", "mixed"])
def test_language_fallback(product, language):
    from app.email_language import BENGALI_LETTERS
    result = copy_engine.generate(product, sender_name="Test Sender", language=language)
    for k in ("subject", "body", "preview_text", "cta_label"):
        assert result[k].strip()
    has_bangla = bool(BENGALI_LETTERS.search(result["body"]))
    assert has_bangla == (language != "en")
    assert ('lang="bn"' in result["body_html"]) == (language != "en")
    assert "Test Sender" in result["body_html"]
    assert "utm_source=Sendwise" in result["cta_url"]
    if language == "bn":
        assert "\u09b9\u09cd\u09af\u09be\u09b2\u09cb," in result["body"]
        assert "Best regards," not in result["body_html"]


def test_custom_html_persists_safely_and_requires_replace_confirmation(db):
    c = models.Campaign(slug="demo", title="Demo", product="Managerium",
                        emails_json=[{"ref": "E1", "subject": "Demo"}])
    db.add(c)
    db.commit()
    blob = ('<table><tr><td style="color:red">Your draft</td></tr></table>'
            '<script>alert(1)</script><a data-sendwise-cta href="https://example.test/">Book</a>'
            '<img src="https://example.test/logo.png" alt="Logo">')
    args = routes.EmailsIn(emails=[{"ref": "E1", "subject": "Demo", "custom_html": blob}])
    preview = routes.preview_custom_email(c.slug, routes.CustomEmailPreview(html=blob), db)
    assert "custom_html" not in c.emails_json[0]
    assert "alert(1)" not in preview["html"]
    routes.update_emails(c.slug, args, db)
    row = c.emails_json[0]
    assert "color:red" in row["custom_html"]
    final = routes._final_html(c, row, "https://sendwise.example/unsub")
    assert "Your draft" in final and "https://sendwise.example/unsub" in final
    assert "managerium-erp-demo" in final and "utm_source=Sendwise" in final
    assert "https://example.test/" + '"' not in final
    with pytest.raises(HTTPException) as err:
        routes.update_emails(c.slug, routes.EmailsIn(emails=[{"ref": "E1", "body": "Edit"}]), db)
    assert err.value.status_code == 409
    with pytest.raises(HTTPException) as err:
        routes.generate_copy(c.slug, db)
    assert err.value.status_code == 409


def test_dashboard_preserves_confirmed_delivered_and_uses_all_sent_for_bounces():
    totals = {"sent": 1000, **delivery_sync.delivery_metrics(1000, 62, 38, 0)}
    assert routes._delivery_kpi(totals)["value"] == "-"
    assert routes._delivery_kpi(totals, bounce=True)["value"] == "3.8%"
    assert totals["delivered"] == 62


def test_signed_webhook_removes_first_bounce(db):
    import asyncio
    import base64
    import hashlib
    import hmac
    import json

    email = "webhook@example.test"
    contact = models.Contact(email=email)
    audience = models.Audience(name="Main")
    url = "https://example.test/api/sendclean/webhook"
    db.add_all([contact, audience, models.Campaign(slug="webhook", title="Webhook test"),
                models.Setting(key=routes.WEBHOOK_KEY_SETTING, value="test-secret"),
                models.Setting(key=routes.WEBHOOK_URL_SETTING, value=url)])
    db.flush()
    db.add(models.AudienceMember(audience_id=audience.id, contact_id=contact.id))
    db.commit()
    set_audience_bounce_protection(audience.id, BouncePreference(enabled=True), db)

    body = {"events": json.dumps([{"event": "soft_bounce", "email": email,
                                    "x_unique_id": "sw-seq-webhook-E1-aabbccdd11"}])}
    digest = hmac.new(b"test-secret", (url + "events" + body["events"]).encode(), hashlib.sha1).digest()

    class Request:
        headers = {"x-sendcleantes-signature": base64.b64encode(digest).decode()}

        async def form(self):
            return body

    asyncio.run(routes.sendclean_webhook(Request(), db))
    assert db.query(models.AudienceMember).count() == 0
    assert db.query(models.AudienceBounceBlock).one().reason == "soft_bounce"
    asyncio.run(routes.sendclean_webhook(Request(), db))
    assert db.query(models.DeliveryStatus).count() == 1
    assert db.query(models.Setting).filter_by(key=routes.SOFT_BOUNCE_SETTING).one().value == json.dumps({email: 1})
