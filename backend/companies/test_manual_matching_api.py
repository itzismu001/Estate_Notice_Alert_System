"""Regression tests for staff-initiated matching and delivery isolation."""
from io import StringIO
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase
from rest_framework.test import APIClient

from companies.models import Company
from matching.models import PropertyMatch, PropertyMatchEvidence
from matching.services.verified_associations import record_review, review_snapshot
from monitoring.models import CompanyAlert, MonitoringMatchProvenance
from notices.models import Notice, NoticeEntity
from notifications.models import CompanyAlertDelivery
from properties.models import Property, PropertyIdentifier


class ManualMatchingTests(TestCase):
    url = "/api/v1/internal/property-matches/run/"

    @classmethod
    def setUpTestData(cls):
        call_command("setup_internal_roles", apply=True, stdout=StringIO())
        User = get_user_model()
        cls.manager = User.objects.create_user(username="manual_manager", is_staff=True)
        cls.manager.groups.add(Group.objects.get(name="EstateGuard Managers"))
        cls.employee = User.objects.create_user(username="manual_employee", is_staff=True)
        cls.employee.groups.add(Group.objects.get(name="EstateGuard Employees"))
        cls.customer = User.objects.create_user(username="manual_customer")
        cls.owner = User.objects.create_user(
            username="manual_owner", is_staff=True, is_superuser=True,
        )
        cls.company = Company.objects.create(
            company_code="MANUAL001", name="Synthetic Manual Matching Company",
            contact_person="Demo Manager", email="manual@example.com",
            phone="+12025550101", address="Test Address", city="Bengaluru",
            postal_code="560001", status="ACTIVE",
        )
        cls.prop = Property.objects.create(
            company=cls.company, property_code="MANUALPROP001",
            project_name="Synthetic Matching Property",
            property_type="RESIDENTIAL", current_owner="Demo Owner",
            state="Karnataka", district="Bengaluru Urban",
            taluk="Bengaluru North", village="Mallathahalli",
            monitoring_status="ACTIVE",
        )
        PropertyIdentifier.objects.create(
            property=cls.prop, identifier_type="SURVEY", value="24", hissa_number="2",
        )
        cls.notice = Notice.objects.create(
            title="Synthetic notice", notice_type="GENERAL_PROPERTY_NOTICE",
            notice_text="Survey Number 24/2, Mallathahalli, Bengaluru North.",
            confidence="HIGH", status="APPROVED",
        )
        cls.entities = [
            NoticeEntity.objects.create(
                notice=cls.notice, entity_type=kind, value=value,
                source_text=value, confidence="LOW",
            )
            for kind, value in [
                ("SURVEY_NUMBER", "24/2"),
                ("LOCATION", "Village: Mallathahalli"),
                ("LOCATION", "Taluk: Bengaluru North"),
            ]
        ]

    def setUp(self):
        self.client = APIClient()
        self.client.force_login(self.manager)

    def request_run(self, **changes):
        data = {
            "company_id": self.company.pk, "property_id": self.prop.pk,
            "scope": "selected", "notice_id": self.notice.pk,
        }
        data.update(changes)
        if data["scope"] != "selected":
            data.pop("notice_id", None)
        return self.client.post(self.url, data, format="json")

    def verify(self):
        snapshot = review_snapshot(notice_id=self.notice.pk, reviewer=self.owner)
        record_review(
            notice_id=self.notice.pk, reviewer=self.owner,
            expected_digest=snapshot["digest"], expected_revision=snapshot["revision"],
            decision="VERIFIED", assignments=[(row.pk, "A") for row in self.entities],
            reason="Checked synthetic fixture evidence.",
        )

    def assert_no_delivery(self):
        self.assertEqual(CompanyAlert.objects.count(), 0)
        self.assertEqual(CompanyAlertDelivery.objects.count(), 0)

    def test_verified_match_and_repeat(self):
        self.verify()
        response = self.request_run()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["created"], 1, response.data)
        self.assertFalse(response.data["automatic_alert_allowed"])
        match = PropertyMatch.objects.get()
        self.assertEqual(match.review_status, "PENDING_REVIEW")
        self.assertTrue(PropertyMatchEvidence.objects.filter(match=match).exists())
        self.assertEqual(MonitoringMatchProvenance.objects.count(), 1)
        second = self.request_run()
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.data["created"], 0)
        self.assertEqual(PropertyMatch.objects.count(), 1)
        self.assertEqual(MonitoringMatchProvenance.objects.count(), 1)
        self.assert_no_delivery()

    def test_unverified_notice(self):
        response = self.request_run()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["results"][0]["status"], "MANUAL_REVIEW")
        self.assertEqual(PropertyMatch.objects.count(), 0)
        self.assert_no_delivery()

    def test_catalogues_and_access(self):
        cases = [
            ("companies", {}, self.company.pk),
            ("properties", {"company_id": self.company.pk}, self.prop.pk),
            ("notices", {"search": str(self.notice.pk)}, self.notice.pk),
        ]
        for kind, params, expected_id in cases:
            response = self.client.get(self.url, {"kind": kind, **params})
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual([row["id"] for row in response.data["results"]], [expected_id])

        for user in [self.employee, self.customer, None]:
            self.client.logout()
            if user:
                self.client.force_login(user)
            self.assertIn(self.client.get(self.url, {"kind": "companies"}).status_code, [401, 403])
            self.assertIn(self.request_run().status_code, [401, 403])
        self.assertEqual(PropertyMatch.objects.count(), 0)

    def test_wrong_company_and_inactive_property(self):
        self.assertEqual(self.request_run(company_id=self.company.pk + 1).status_code, 400)
        Property.objects.filter(pk=self.prop.pk).update(monitoring_status="PAUSED")
        self.assertEqual(self.request_run().status_code, 400)
        self.assertEqual(PropertyMatch.objects.count(), 0)

    def test_bulk_limit_and_date_without_edition(self):
        Notice.objects.create(title="Another synthetic notice", status="APPROVED")
        with patch("companies.manual_matching_api.MAX_NOTICES", 1):
            self.assertEqual(self.request_run(scope="all").status_code, 400)
        self.assertEqual(
            self.request_run(scope="date", publication_date="2026-12-29").status_code, 400,
        )
        self.assertEqual(PropertyMatch.objects.count(), 0)

    def test_unapproved_notice_excluded(self):
        Notice.objects.filter(pk=self.notice.pk).update(status="NEEDS_REVIEW")
        self.assertEqual(self.request_run().status_code, 400)
        self.assertEqual(PropertyMatch.objects.count(), 0)
        self.assert_no_delivery()
