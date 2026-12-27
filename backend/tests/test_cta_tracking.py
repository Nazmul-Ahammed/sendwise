import unittest
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import models
from app.routes import campaign_clickmap, campaign_engagement, _final_html
from app.tracking import rewrite_links
from app.copy_engine import generate, locked_cta_url
from app.email_templates import body_to_html


class MandatoryCtaTrackingTests(unittest.TestCase):
    destinations = {
        "Managerium": ("https://ibos.io/managerium/", "managerium-erp-demo"),
        "PeopleDesk": ("https://ibos.io/best-hr-software-in-bangladesh/", "demo"),
        "PrimeVAT": ("https://ibos.io/vat-management-software-solution-primevat/", "demo"),
        "Travilo": ("https://travilo.io/book-your-free-demo-form", ""),
        "TrackForce": ("https://trackforce.io/contact", ""),
    }

    def assert_mandatory_tracking(self, url, campaign_name):
        parts = urlsplit(url)
        params = parse_qs(parts.query)
        self.assertEqual(params["utm_source"], ["Sendwise"])
        self.assertEqual(params["utm_medium"], ["Email Marketing"])
        self.assertEqual(params["utm_campaign"], [campaign_name])
        self.assertEqual(params["utm_term"], ["Winter_Sale"])
        self.assertEqual(params["utm_content"], ["E3_bottom_primary_cta"])

    def test_locked_destinations_and_utm_rules_for_all_five_products(self):
        campaign_name = "24 Nov | Winter Demo"
        for product, (base, fragment) in self.destinations.items():
            with self.subTest(product=product):
                url = locked_cta_url(product, campaign_name, "E3")
                parts = urlsplit(url)
                self.assertEqual(f"{parts.scheme}://{parts.netloc}{parts.path}", base)
                self.assertEqual(parts.fragment, fragment)
                self.assert_mandatory_tracking(url, campaign_name)

    def test_agent_generation_uses_campaign_title_not_internal_slug(self):
        result = generate(
            "Travilo", campaign_slug="internal-slug", campaign_name="24 Nov | Travilo",
            email_ref="E1",
        )
        params = parse_qs(urlsplit(result["cta_url"]).query)
        self.assertEqual(params["utm_campaign"], ["24 Nov | Travilo"])
        self.assertEqual(params["utm_source"], ["Sendwise"])
        self.assertEqual(params["utm_medium"], ["Email Marketing"])
        self.assertEqual(params["utm_term"], ["Winter_Sale"])

    def test_send_time_override_replaces_stale_saved_destination(self):
        forced = locked_cta_url("TrackForce", "Old Live Campaign", "E2")
        html = body_to_html(
            "Hi there,\n\nBook now -> https://old.example/demo\n\nBest regards,\nTrackForce",
            product="trackforce", cta_url="https://old.example/demo", cta_text="Book now",
            force_cta_url=forced,
        )
        self.assertIn("https://trackforce.io/contact?", html)
        self.assertNotIn("https://old.example/demo", html)
        params = parse_qs(urlsplit(forced).query)
        self.assertEqual(params["utm_campaign"], ["Old Live Campaign"])


class CampaignClickMapTests(unittest.TestCase):
    def test_top_links_and_tracking_preserve_full_campaign_url_per_email(self):
        engine = create_engine("sqlite:///:memory:")
        self.addCleanup(engine.dispose)
        models.Base.metadata.create_all(engine)
        name = "10 December | Travilo"
        base = "https://travilo.io/book-your-free-demo-form"
        row = {"ref": "E1", "body": "Explore Travilo -> " + base}
        with Session(engine) as db:
            campaign = models.Campaign(slug="travilo", title=name, product="Travilo",
                                       emails_json=[row])
            db.add(campaign)
            for ref in ["E1", "E1", "E2"]:
                db.add(models.EngagementEvent(
                    campaign_slug="travilo", event_type="click", email="a@example.com",
                    ref=ref, raw_json={"target": base + "?utm_source=Sendwise"}))
            db.commit()
            report = campaign_engagement("travilo", db)
            expected = locked_cta_url("Travilo", name, "E1")
            self.assertEqual(report["mailchimp"]["top_links"], [
                {"url": expected, "clicks": 2},
                {"url": locked_cta_url("Travilo", name, "E2"), "clicks": 1},
            ])
            html = rewrite_links(_final_html(campaign, row), "https://example.com", "token")
            redirect = html.split('href="', 1)[1].split('"', 1)[0]
            self.assertEqual(parse_qs(urlsplit(redirect).query)["u"], [expected])

    def test_legacy_cta_counts_merge_without_changing_original_targets(self):
        engine = create_engine("sqlite:///:memory:")
        self.addCleanup(engine.dispose)
        models.Base.metadata.create_all(engine)
        title = "9 December | Managerium"
        canonical = locked_cta_url("Managerium", title, "E1")
        legacy = "https://ibos.io/managerium/?utm_source=Sendwise"
        unrelated = "https://ibos.io/managerium/?utm_source=Other"
        with Session(engine) as db:
            db.add(models.Campaign(
                slug="managerium-click-map", title=title, status="sent", product="Managerium",
                emails_json=[{
                    "ref": "E1", "body": "Explore Managerium ERP -> https://ibos.io/managerium/",
                }]
            ))
            for email, target in [
                ("a@example.com", legacy), ("a@example.com", canonical),
                ("b@example.com", legacy), ("c@example.com", unrelated),
                ("d@example.com", ""),
            ]:
                db.add(models.EngagementEvent(
                    campaign_slug="managerium-click-map", ref="E1", email=email,
                    event_type="click", raw_json={"target": target},
                ))
            db.commit()
            result = campaign_clickmap("managerium-click-map", db)
            email = result["emails"][0]
            self.assertEqual(email["clicks"], 4)
            self.assertEqual(email["unique_clickers"], 3)
            self.assertEqual(len(email["links"]), 1)
            link = email["links"][0]
            self.assertEqual(link["text"], "Explore Managerium ERP")
            self.assertEqual(link["url"], canonical)
            self.assertEqual(link["clicks"], 3)
            self.assertEqual(link["unique_clickers"], 2)
            self.assertEqual(link["historical_clicks"], 2)
            self.assertEqual(result["totals"]["clicks_unplaced"], 2)
            self.assertEqual(db.query(models.EngagementEvent).first().raw_json["target"], legacy)


if __name__ == "__main__":
    unittest.main()
