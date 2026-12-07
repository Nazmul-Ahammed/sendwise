"""Regression coverage for timeout-safe campaign enrollment and first dispatch."""
import unittest
from smtplib import SMTPDataError
from datetime import timedelta
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import models
from app import routes
from app import sequence_engine as seq


class SequenceQueueTests(unittest.TestCase):
    def setUp(self):
        engine = create_engine("sqlite:///:memory:")
        models.Base.metadata.create_all(engine)
        self.db = sessionmaker(bind=engine)()
        self.campaign = models.Campaign(
            slug="queue-probe",
            title="Queue probe",
            status="approved",
            product="Turbo Guard",
            sender_name="Sendwise",
            sender_email="sender@example.com",
            sequence_json=[{
                "stage": 1,
                "delay_value": 0,
                "delay_unit": "day",
                "emails": [{"ref": "E1"}],
            }],
            emails_json=[{
                "ref": "E1",
                "subject": "Probe",
                "body": "Hello",
                "cta_url": "https://example.com",
                "cta_label": "Learn more",
            }],
        )
        self.db.add(self.campaign)
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_queue_is_idempotent_and_does_not_send(self):
        with patch.object(seq, "_send_one") as send:
            first = seq.queue_enrollments(
                self.db, self.campaign, ["A@Example.com", "a@example.com", "b@example.com"])
            second = seq.queue_enrollments(
                self.db, self.campaign, ["a@example.com", "b@example.com"])

        self.assertEqual(first["queued"], 2)
        self.assertEqual(first["already_enrolled"], 0)
        self.assertEqual(second["queued"], 0)
        self.assertEqual(second["already_enrolled"], 2)
        self.assertEqual(self.db.query(models.SequenceEnrollment).count(), 2)
        send.assert_not_called()

    def test_dispatch_sends_the_queued_initial_email_once(self):
        seq.queue_enrollments(self.db, self.campaign, ["a@example.com"])
        credentials = {"owner_id": "owner", "token": "token", "smtp_user_name": "smtp"}

        with patch.object(seq.ep, "credentials", return_value=credentials), \
                patch.object(seq, "_send_one", return_value="xid-1") as send:
            result = seq.dispatch(self.db, limit=10)
            second = seq.dispatch(self.db, limit=10)

        row = self.db.query(models.SequenceEnrollment).one()
        self.assertEqual(len(result["sent"]), 1)
        self.assertEqual(len(second["sent"]), 0)
        self.assertEqual(row.current_ref, "E1")
        self.assertEqual(row.pending_ref, "")
        self.assertEqual(row.status, "active")
        self.assertEqual(self.db.query(models.SendRecord).count(), 1)
        send.assert_called_once()

    def test_dispatch_never_sends_a_paused_campaign(self):
        seq.queue_enrollments(self.db, self.campaign, ["paused@example.com"])
        self.campaign.status = "paused"
        self.db.commit()
        credentials = {"owner_id": "owner", "token": "token", "smtp_user_name": "smtp"}

        with patch.object(seq.ep, "credentials", return_value=credentials), \
                patch.object(seq, "_send_one", return_value="xid") as send:
            result = seq.dispatch(self.db, limit=10)

        row = self.db.query(models.SequenceEnrollment).one()
        self.assertEqual(row.status, "paused")
        self.assertEqual(len(result["paused"]), 1)
        self.assertEqual(len(result["sent"]), 0)
        send.assert_not_called()

    def test_dispatch_stops_a_mandatory_blocked_sender(self):
        seq.queue_enrollments(self.db, self.campaign, ["blocked@example.com"])
        self.campaign.sender_email = "hello@ibos.io"
        self.db.commit()
        credentials = {"owner_id": "owner", "token": "token", "smtp_user_name": "smtp"}

        with patch.object(seq.ep, "credentials", return_value=credentials), \
                patch.object(seq, "_send_one", return_value="xid") as send:
            result = seq.dispatch(self.db, limit=10)

        row = self.db.query(models.SequenceEnrollment).one()
        self.assertEqual(row.status, "paused")
        self.assertEqual(len(result["paused"]), 1)
        self.assertIn("mandatory policy", result["paused"][0])
        send.assert_not_called()

    def test_pause_campaign_stops_active_enrollments(self):
        seq.queue_enrollments(self.db, self.campaign, ["a@example.com", "b@example.com"])

        result = routes.pause_campaign(self.campaign.slug, self.db)

        self.assertEqual(result["status"], "paused")
        self.assertEqual(result["stopped_enrollments"], 2)
        self.assertEqual(
            self.db.query(models.SequenceEnrollment)
            .filter(models.SequenceEnrollment.status == "active").count(),
            0,
        )

    def test_dispatch_stops_at_the_hourly_budget(self):
        seq.queue_enrollments(self.db, self.campaign, ["a@example.com", "b@example.com"])
        credentials = {"owner_id": "owner", "token": "token", "smtp_user_name": "smtp"}

        with patch.object(seq.ep, "credentials", return_value=credentials), \
                patch.object(seq, "MAX_SENDS_PER_HOUR", 1), \
                patch.object(seq, "_sends_last_hour", return_value=0), \
                patch.object(seq, "_send_one", return_value="xid") as send:
            result = seq.dispatch(self.db, limit=10)

        self.assertEqual(len(result["sent"]), 1)
        self.assertEqual(result["deferred"], 1)
        self.assertEqual(send.call_count, 1)
        self.assertEqual(
            self.db.query(models.SequenceEnrollment)
            .filter(models.SequenceEnrollment.current_ref == "").count(),
            1,
        )

    def test_provider_total_quota_preserves_the_queue_and_stops_repeated_attempts(self):
        seq.queue_enrollments(self.db, self.campaign, ["a@example.com", "b@example.com"])
        self.db.add(models.Setting(key="send_transport", value="smtp"))
        self.db.commit()

        with patch.object(seq, "_send_one", side_effect=SMTPDataError(553, b"Total limit reached [2]")) as send:
            result = seq.dispatch(self.db)
            seq.dispatch(self.db)

        send.assert_called_once()
        self.assertEqual(result["deferred"], 2)
        rows = self.db.query(models.SequenceEnrollment).all()
        self.assertTrue(all(row.status == "active" and not row.attempts and not row.pending_ref for row in rows))
        self.assertEqual(self.db.query(models.SendRecord).count(), 0)

    def test_scoped_recovery_respects_its_hourly_budget_during_smtp_cooldown(self):
        seq.queue_enrollments(self.db, self.campaign, ["a@example.com", "b@example.com"])
        self.db.add_all([
            models.Setting(key="send_transport", value="smtp"),
            models.Setting(key="sequence_api_recovery_campaigns", value=self.campaign.slug),
            models.Setting(key="sequence_smtp_quota_until", value=seq._iso(seq._now() + timedelta(hours=1))),
        ])
        self.db.commit()
        with patch.object(seq, "API_RECOVERY_SENDS_PER_HOUR", 1), patch.object(seq, "_send_one", return_value="xid") as send:
            first = seq.dispatch(self.db)
            second = seq.dispatch(self.db)
        self.assertEqual(seq._transport(self.db, self.campaign.slug), "api")
        self.assertEqual(seq._transport(self.db, "different"), "smtp")
        self.assertEqual(len(first["sent"]), 1)
        self.assertEqual(len(second["sent"]), 0)
        send.assert_called_once()

    def test_dispatch_window_follows_the_due_date_not_table_order(self):
        """A pass must look at the earliest due work, not an arbitrary 300 rows.

        The production failure: 6,472 enrollments were past due, but every tick read
        the same 300 rows that were waiting on a future date, sent nothing, and the
        due work was never reached. E1 had gone out; E2-E9 stalled behind it.
        """
        now = seq._now()
        # Inserted first, so a table-order LIMIT would pick these and send nothing.
        for offset_days in (10, 8, 6):
            self.db.add(models.SequenceEnrollment(
                campaign_slug=self.campaign.slug, email=f"waiting{offset_days}@example.com",
                status="active", current_ref="", token=f"tok-{offset_days}",
                next_due_at=seq._iso(now + timedelta(days=offset_days))))
        self.db.add(models.SequenceEnrollment(
            campaign_slug=self.campaign.slug, email="due-now@example.com",
            status="active", current_ref="", token="tok-due",
            next_due_at=seq._iso(now - timedelta(hours=4))))
        self.db.commit()

        credentials = {"owner_id": "owner", "token": "token", "smtp_user_name": "smtp"}
        with patch.object(seq.ep, "credentials", return_value=credentials), \
                patch.object(seq, "_send_one", return_value="xid") as send:
            result = seq.dispatch(self.db, limit=2)

        self.assertEqual(len(result["sent"]), 1)
        self.assertIn("due-now@example.com", result["sent"][0])
        send.assert_called_once()


if __name__ == "__main__":
    unittest.main()
