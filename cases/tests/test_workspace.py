import csv
import io
from datetime import timedelta
from http import HTTPStatus
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from cases.management.commands.load_snapshot import samples
from cases.models import Decision, Visitor
from cases.scoring import validate
from scoring.model import FEATURES

DETAIL = "/visitors/RR-1001/"
REVIEW = DETAIL + "review/"
CHOICE = {"revision": 0, "state": "priority", "reason": "absence"}


def seed():
    call_command("load_snapshot", "--sample", stdout=io.StringIO())


class SnapshotTests(TestCase):
    def test_empty_is_not_healthy(self):
        self.assertEqual(self.client.get("/healthz/").status_code, 503)

    def test_load_repeat_unchanged(self):
        seed()
        seed()
        self.assertEqual(Visitor.objects.count(), 240)
        self.assertEqual(self.client.get("/healthz/").json(), {"status": "ready"})
        self.assertEqual(Visitor.objects.filter(tier="high").count(), 68)

    def test_invalid_row_aborts_whole_batch(self):
        rows = list(samples())
        for key, bad in [
            ("reference", "=123"),
            ("active_days", 0),
            ("recent_events", 900),
            ("orders", -1),
            ("events", None),
            ("days_since_order", 61),
            ("span_days", 100),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate({**rows[0], key: bad})
        with self.assertRaises(ValueError):
            validate({**rows[0], "inactive": 1})
        with TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.csv"
            with path.open("w", newline="") as stream:
                w = csv.DictWriter(stream, fieldnames=["reference", *FEATURES])
                w.writeheader()
                w.writerows([rows[0], rows[0]])
            with self.assertRaises(CommandError):
                call_command("load_snapshot", "--csv", path)
            self.assertFalse(Visitor.objects.exists())

    def test_snapshot_cannot_be_silently_replaced(self):
        seed()
        Visitor.objects.filter(pk="RR-1001").delete()
        with self.assertRaises(CommandError):
            seed()
        self.assertEqual(Visitor.objects.count(), 239)

    @override_settings(DEMO=True)
    def test_public_import_refused_before_opening_file(self):
        with self.assertRaises(CommandError):
            call_command("load_snapshot", "--csv", "anything.csv")


@override_settings(DEMO=True)
class DemoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()

    def test_filters_and_sort(self):
        r = self.client.get("/?tier=high&sort=lowest")
        self.assertEqual(r.context["page"].paginator.count, 68)
        scores = [item.score for item in r.context["page"]]
        self.assertEqual(scores, sorted(scores))
        self.assertEqual(r.context["summary"]["total"], 240)
        self.assertContains(self.client.get("/?q=rr-1001"), "RR-1001")
        self.assertContains(self.client.get("/?q=missing"), "No visitors match")
        self.assertEqual(self.client.get("/?q=x&tier=invalid").status_code, 400)
        self.assertEqual(self.client.get("/queue.csv?stream=1&sort=bad").status_code, 400)

    def test_csv_limits_and_header(self):
        rows = list(
            csv.reader(io.StringIO(self.client.get("/queue.csv?tier=medium").content.decode()))
        )
        self.assertEqual(len(rows), 43)
        self.assertEqual(
            rows[0], ["reference", "score", "risk_tier", "review_status", "model_version"]
        )
        self.assertTrue(all(row[2] == "medium" for row in rows[1:]))

    def test_stale_tabs_cannot_overwrite(self):
        self.client.get(DETAIL)
        self.assertEqual(self.client.post(REVIEW, CHOICE).status_code, 302)
        self.assertEqual(self.client.post(REVIEW, CHOICE).status_code, HTTPStatus.CONFLICT)
        self.assertEqual(
            self.client.post(REVIEW, {**CHOICE, "revision": 1, "state": "done"}).status_code,
            302,
        )
        self.assertEqual(
            list(Decision.objects.values_list("revision", "state")),
            [(2, "done"), (1, "priority")],
        )
        self.assertEqual(self.client.get("/?state=priority").context["page"].paginator.count, 0)
        self.assertEqual(self.client.get("/").context["summary"]["completed"], 1)

    def test_reviewer_scope_and_cache_headers(self):
        self.client.get(DETAIL)
        self.client.post(REVIEW, CHOICE)
        peer = Client()
        self.assertEqual(self.client.get("/?state=priority").context["page"].paginator.count, 1)
        self.assertEqual(peer.get("/?state=priority").context["page"].paginator.count, 0)
        self.assertNotContains(peer.get(DETAIL), "Long absence</span>")
        self.assertNotIn(b"RR-1001", peer.get("/queue.csv?state=priority").content)
        self.assertIn("no-store", peer.get("/").headers["Cache-Control"])

    def test_reject_bad_review_inputs(self):
        self.assertEqual(self.client.post(REVIEW, CHOICE).status_code, 403)
        self.client.get(DETAIL)
        self.assertEqual(self.client.get(REVIEW).status_code, 405)
        self.assertEqual(self.client.post(REVIEW, {**CHOICE, "state": "bad"}).status_code, 400)
        self.assertEqual(self.client.post(REVIEW, {**CHOICE, "reason": "bad"}).status_code, 400)
        self.assertEqual(self.client.get("/visitors/UNKNOWN/").status_code, 404)
        self.assertFalse(Decision.objects.exists())

    def test_back_target_is_limited_to_queue(self):
        self.client.get(DETAIL)
        r = self.client.post(REVIEW + "?back=https://example.org", CHOICE)
        self.assertRedirects(r, reverse("queue"))

    def test_csrf_is_required(self):
        browser = Client(enforce_csrf_checks=True)
        browser.get(DETAIL)
        self.assertEqual(browser.post(REVIEW, CHOICE).status_code, 403)
        self.assertEqual(
            browser.post(
                REVIEW, CHOICE, HTTP_X_CSRFTOKEN=browser.cookies["csrftoken"].value
            ).status_code,
            302,
        )

    def test_expiration_does_not_remove_private_reviews(self):
        for reviewer in ("demo:one", "user:4"):
            Decision.objects.create(
                visitor_id="RR-1001", reviewer=reviewer, **{**CHOICE, "revision": 1}
            )
        Decision.objects.update(created_at=timezone.now() - timedelta(days=2))
        call_command("expire_reviews", stdout=io.StringIO())
        self.assertEqual(Decision.objects.get().reviewer, "user:4")

    def test_report(self):
        response = self.client.get("/method/")
        self.assertContains(response, "Logistic regression")
        self.assertContains(response, "0.775")


@override_settings(DEMO=False)
class AnalystTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        seed()
        cls.first = get_user_model().objects.create_user(
            username="one", password="sample-test-only"
        )
        cls.second = get_user_model().objects.create_user(username="two")

    def test_auth_required(self):
        for path in ["/", DETAIL, "/queue.csv"]:
            self.assertRedirects(
                self.client.get(path), "/login/?next=" + path, fetch_redirect_response=False
            )
        self.assertEqual(self.client.post(REVIEW, CHOICE).status_code, 302)
        self.assertFalse(Decision.objects.exists())

    def test_decisions_follow_private_account(self):
        self.assertTrue(self.client.login(username="one", password="sample-test-only"))
        self.client.post(REVIEW, CHOICE)
        self.client.force_login(self.second)
        self.assertEqual(self.client.get("/").context["summary"]["completed"], 0)
        self.client.force_login(self.first)
        self.assertEqual(self.client.get("/").context["summary"]["completed"], 1)


class ModelReportTests(TestCase):
    def test_review_capacity(self):
        r = self.client.get("/method/?budget=10")
        self.assertEqual(r.context["served"]["reviewed"], 694)
        self.assertEqual(r.context["served"]["inactive"], 675)
        self.assertEqual(r.context["rows"][0]["inactive"] - r.context["served"]["inactive"], 4)
        all_rows = self.client.get("/method/?budget=100").context["rows"]
        self.assertTrue(all(row["inactive"] == 6319 for row in all_rows))
        self.assertEqual(self.client.get("/method/?budget=unknown").status_code, 400)

    def test_report_includes_the_paired_comparison(self):
        response = self.client.get("/method/")
        self.assertContains(response, "2000 times")
        self.assertContains(response, "-0.0060 to 0.0156")
        self.assertContains(response, "0.0305 to 0.0499")
