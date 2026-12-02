import unittest
from datetime import date
from unittest.mock import patch
from zoneinfo import ZoneInfo

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models
from app.dated_engagement import engagement_for_date, engagement_for_range
from app.db import Base
from app.routes import CampaignReportEmailIn, email_campaign_engagement


class DatedEngagementTests(unittest.TestCase):
    def test_email_contains_only_the_selected_snapshot(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        report = CampaignReportEmailIn(
            from_date=date(2026, 11, 24), to_date=date(2026, 11, 25),
            to=["reports@example.test"], columns=["Campaign / Email", "Sent"],
            rows=[{"cells": ["Travilo <E9>", "1"], "summary": False}],
        )
        with Session(engine) as db, patch("app.routes._deliver_report", return_value=(True, None)) as send:
            self.assertTrue(email_campaign_engagement(report, db)["delivered"])
            html = send.call_args.kwargs["extra_html"]
            self.assertIn("Travilo &lt;E9&gt;", html)
            self.assertNotIn("Open Rate", html)
            self.assertNotIn("E1", html)
            self.assertIn("Travilo <E9> | 1", send.call_args.kwargs["plain_text"])

    def test_local_send_date_and_message_id_define_the_cohort(self):
        engine = create_engine("sqlite://")
        self.addCleanup(engine.dispose)
        Base.metadata.create_all(engine)
        day = date(2026, 11, 21)
        tz = ZoneInfo("Asia/Dhaka")
        targets = [
            {"stage": 1, "open_min": 50, "click_min": 50},
            {"stage": 2, "open_min": 50, "click_min": 50},
        ]
        with Session(engine) as db:
            db.add_all([
                models.Campaign(slug="people", title="PeopleDesk launch", product="PeopleDesk",
                                emails_json=[{"ref": "E1"}, {"ref": "E2"}, {"ref": "E3"}]),
                models.Campaign(slug="oneoff", title="One-off",
                                delivery_json={"sent_at": "2026-11-21T07:00:00Z",
                                               "recipients": [{"email": "one@example.test", "x_unique_id": "one"}]}),
                models.SequenceEnrollment(campaign_slug="people", token="a", email="a@example.test",
                                          history_json=[
                                              {"ref": "E1", "x_unique_id": "a1", "sent_at": "2026-11-20T18:00:00Z"},
                                              {"ref": "E2", "x_unique_id": "a2", "sent_at": "2026-11-21T18:00:00Z"},
                                          ]),
                models.SequenceEnrollment(campaign_slug="people", token="b", email="b@example.test",
                                          history_json=[
                                              {"ref": "E1", "x_unique_id": "b1", "sent_at": "2026-11-21T11:00:00+06:00"},
                                          ]),
                # The ledger's first attempt for E2 predates successful dispatch.
                models.SendRecord(campaign_slug="people", email="a@example.test", ref="E2",
                                  x_unique_id="a2", first_sent_at="2026-11-21T15:00:00Z"),
                models.SendRecord(campaign_slug="oneoff", email="one@example.test", ref="E1",
                                  x_unique_id="one", first_sent_at="2026-11-21T07:00:00Z"),
                models.SendRecord(campaign_slug="oneoff", email="failed@example.test", ref="E1",
                                  status="failed", first_sent_at="2026-11-21T07:00:00Z"),
            ])
            for email, xid, event, machine in [
                ("a@example.test", "a1", "open", False),
                ("a@example.test", "a1", "open", False),
                ("b@example.test", "b1", "open", True),
                ("b@example.test", "b1", "click", False),
                ("a@example.test", "a2", "click", False),
                ("wrong@example.test", "a1", "click", False),
            ]:
                db.add(models.EngagementEvent(email=email, x_unique_id=xid, event_type=event,
                                              is_machine=machine, occurred_at="2026-11-25T00:00:00Z"))
            db.commit()
            result = engagement_for_date(db, day, tz, targets)
            oneoff, people = result["campaigns"]
            self.assertEqual([oneoff["sent"], people["sent"]], [1, 2])
            self.assertEqual(people["product"], "PeopleDesk")
            e1, = people["emails"]
            self.assertEqual((e1["date"], e1["open_rate"], e1["click_rate"]), ("2026-11-21", 50, 50))
            self.assertEqual((e1["achievement_open"], e1["achievement_click"]), (100, 100))
            range_result = engagement_for_range(db, day, date(2026, 11, 22), tz, targets)
            ranged_people = range_result["campaigns"][1]
            self.assertEqual(ranged_people["sent"], 3)
            self.assertEqual((ranged_people["date"], ranged_people["last_date"]), ("2026-11-21", "2026-11-22"))
            self.assertEqual([(r["ref"], r["date"], r["sent"]) for r in ranged_people["emails"]],
                             [("E1", "2026-11-21", 2), ("E2", "2026-11-22", 1)])
            self.assertEqual(ranged_people["click_rate"], 66.67)
            self.assertEqual(engagement_for_date(db, date(2026, 11, 20), tz, targets)["campaigns"], [])


if __name__ == "__main__":
    unittest.main()
