import unittest
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models, routes


class DeliveryMetricsTests(unittest.TestCase):
    def test_dashboard_counts_three_steps_for_the_same_recipient(self):
        engine = create_engine("sqlite:///:memory:")
        models.Base.metadata.create_all(engine)
        with Session(engine) as db:
            slug = "delivery-test"
            email = "recipient@example.org"
            db.add(models.Campaign(slug=slug, title="Delivery test", status="live"))
            db.add(models.SequenceEnrollment(
                campaign_slug=slug, email=email, token="delivery-enrollment", history_json=[
                    {"ref": f"E{step}", "x_unique_id": f"message-{step}"}
                    for step in range(1, 5)
                ],
            ))
            for step, status in enumerate(("delivered", "delivered", "queued", "unknown"), 1):
                db.add(models.DeliveryStatus(
                    campaign_slug=slug, email=email, x_unique_id=f"message-{step}",
                    status=status,
                ))
            db.add(models.EngagementEvent(
                campaign_slug=slug, email=email, event_type="delivered", x_unique_id="message-1",
            ))
            db.commit()
            totals = routes._delivery_totals(db)
            self.assertEqual(totals["sent"], 4)
            self.assertEqual(totals["recipients"], 1)
            self.assertEqual(totals["delivered"], 2)
            self.assertEqual(totals["delivery_rate"], 100)
            self.assertEqual(totals["delivery_pending"], 1)
            self.assertEqual(totals["delivery_unknown"], 1)
            self.assertEqual(routes._delivery_kpi(totals)["status"], "info")

            row = db.query(models.DeliveryStatus).filter_by(x_unique_id="message-3").one()
            row.status = "delivered"
            db.commit()
            totals = routes._delivery_totals(db)
            self.assertEqual(totals["delivered"], 3)
            self.assertEqual(totals["delivery_rate"], 100)
        engine.dispose()

    def test_bounces_and_missing_confirmations(self):
        index = {str(i): ("recipient@example.org", "E1") for i in range(3)}
        rows = [SimpleNamespace(x_unique_id="1", status="hard_bounce", checked_at="")]
        result = routes.dstat.message_metrics(index, rows, [])
        self.assertEqual(result["delivery_rate"], 0)
        self.assertEqual(result["bounce_rate"], 100)
        self.assertEqual(result["delivery_unknown"], 2)
        self.assertIsNone(routes.dstat.message_metrics(index, [], [])["delivery_rate"])


    def test_sync_rechecks_old_queued_messages_and_uses_budget_for_other_sends(self):
        engine = create_engine("sqlite:///:memory:")
        models.Base.metadata.create_all(engine)
        with Session(engine) as db:
            db.add(models.Campaign(slug="old", title="Old completed send", status="completed",
                                   delivery_json={"recipients": [
                                       {"email": "one@example.org", "x_unique_id": "queued"},
                                       {"email": "two@example.org", "x_unique_id": "new"},
                                       {"email": "three@example.org", "x_unique_id": "final"},
                                   ]}))
            db.add_all([
                models.DeliveryStatus(campaign_slug="old", x_unique_id="queued",
                                      status="queued", checked_at="2020-01-01T00:00:00+00:00"),
                models.DeliveryStatus(campaign_slug="old", x_unique_id="final", status="delivered"),
            ])
            db.commit()
            with patch("app.delivery_sync.ep.credentials", return_value={"owner_id": "t", "token": "t"}):
                with patch("app.delivery_sync.sc.get_message_info", side_effect=[
                    {"message_data": []}, {"message_data": [{"status": "delivered"}]},
                ]) as lookup:
                    routes.dstat.sync(db, budget=1)
                    routes.dstat.sync(db, budget=1)
                    self.assertEqual([call.args[2] for call in lookup.call_args_list], ["new", "queued"])
            status = db.query(models.DeliveryStatus).filter_by(x_unique_id="queued").one().status
            self.assertEqual(status, "delivered")
        engine.dispose()
