from django.core.exceptions import ValidationError
from django.test import TestCase

from monitoring import test_match_review as fixtures

from monitoring.models import CompanyAlert, AlertHistory
from monitoring.services.alerts import generate_company_alert


class CompanyAlertTests(TestCase):

    def setUp(self):
        fixtures.PropertyMatchReviewTests.setUp(self)

    def confirm(self):
        return fixtures.PropertyMatchReviewTests.review(self)

    def test_confirmed_match_creates_single_alert(self):
        self.confirm()

        first = generate_company_alert(self.match_id)
        second = generate_company_alert(self.match_id)

        self.assertTrue(first["created"])
        self.assertFalse(second["created"])

        self.assertEqual(CompanyAlert.objects.count(), 1)
        self.assertEqual(AlertHistory.objects.count(), 1)

        alert = CompanyAlert.objects.get()

        self.assertEqual(
            alert.company_id,
            self.prop.company_id,
        )

        self.assertFalse(first["external_delivery"])

    def test_pending_match_blocked(self):
        with self.assertRaises(ValidationError):
            generate_company_alert(self.match_id)

        self.assertFalse(CompanyAlert.objects.exists())

    def test_stale_notice_blocked(self):
        self.confirm()

        self.notice.entities.update(
            source_text="Changed after confirmation"
        )

        with self.assertRaises(ValidationError):
            generate_company_alert(self.match_id)

        self.assertFalse(CompanyAlert.objects.exists())

    def test_rejected_match_blocked(self):
        fixtures.PropertyMatchReviewTests.review(
            self, "REJECTED"
        )

        with self.assertRaises(ValidationError):
            generate_company_alert(self.match_id)
