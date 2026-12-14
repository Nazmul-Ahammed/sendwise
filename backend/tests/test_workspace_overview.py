from datetime import datetime, timezone

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models, routes


def test_dashboard_overview_uses_daily_sequence_sends_and_excludes_draft_content():
    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            stamp = datetime.now(timezone.utc).isoformat()
            db.add(models.Campaign(
                title="Travilo December", slug="travilo-dec", product="Travilo", status="live",
                emails_json=[{"ref": "E1", "body_html": "<p>Private HTML</p>"}],
                audience_options={"manual_emails": ["hidden@example.test"]},
            ))
            db.add(models.SequenceEnrollment(
                campaign_slug="travilo-dec", email="hidden@example.test", token="workspace",
                last_sent_at=stamp,
                history_json=[
                    {"ref": "E1", "sent_at": stamp, "x_unique_id": "send-1"},
                    {"ref": "E2", "sent_at": stamp, "x_unique_id": "send-2"},
                    {"ref": "E3", "error": "Not sent", "sent_at": stamp},
                ],
            ))
            db.commit()
            payload = routes.dashboard(db, view="overview")
            assert payload["totals"]["sent"] == 2
            assert payload["clicks_by_day"][-1]["value"] == 2
            recent = payload["recent_campaigns"][0]
            assert recent["slug"] == "travilo-dec"
            assert recent["rates"]["sent"] == 2
            assert recent["email_count"] == 1
            assert "emails" not in recent and "audience_options" not in recent
    finally:
        engine.dispose()


def test_campaign_search_matches_title_and_product_and_picker_stays_small():
    engine = create_engine("sqlite:///:memory:")
    models.Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            db.add_all([
                models.Campaign(title="Winter Sale", slug="winter", product="PrimeVAT"),
                models.Campaign(title="Travel offer", slug="travel", product="Travilo"),
            ])
            db.commit()
            filtered = routes.list_campaigns(db, view="list", q="WINTER primevat")
            assert [item["slug"] for item in filtered["items"]] == ["winter"]
            assert filtered["counts"]["all"] == 1
            picker = routes.list_campaigns(db, view="picker")
            assert len(picker) == 2
            assert set(picker[0]) == {"slug", "title", "product", "status", "launched_at"}
    finally:
        engine.dispose()
