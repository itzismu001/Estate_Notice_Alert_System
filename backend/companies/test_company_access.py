from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.test import TestCase

from companies.models import Company, CompanyMembership

from companies.services.access import (
    get_accessible_companies,
    can_access_company,
    require_company_access,
    is_company_admin,
)

User = get_user_model()


class CompanyAccessTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.company_a = Company.objects.create(
            company_code="CMP001",
            name="Skyline Developers",
            contact_person="Ravi",
            email="ravi@example.com",
            phone="0000000000",
            address="Whitefield",
            city="Bengaluru",
            postal_code="560066",
        )

        cls.company_b = Company.objects.create(
            company_code="CMP002",
            name="ABC Builders",
            contact_person="Arjun",
            email="arjun@example.com",
            phone="0000000001",
            address="Electronic City",
            city="Bengaluru",
            postal_code="560100",
        )

        cls.customer = User.objects.create_user(
            username="customer_a"
        )

        cls.other_customer = User.objects.create_user(
            username="customer_b"
        )

        cls.staff = User.objects.create_user(
            username="staff",
            is_staff=True,
        )

        cls.membership = CompanyMembership.objects.create(
            company=cls.company_a,
            user=cls.customer,
            role=CompanyMembership.Role.VIEWER,
        )

    def test_assigned_company_access(self):
        self.assertTrue(
            can_access_company(
                self.customer,
                self.company_a.pk,
            )
        )

    def test_other_company_access_denied(self):
        self.assertFalse(
            can_access_company(
                self.customer,
                self.company_b.pk,
            )
        )

    def test_anonymous_access_denied(self):
        self.assertFalse(
            can_access_company(
                AnonymousUser(),
                self.company_a.pk,
            )
        )

    def test_unassigned_customer_denied(self):
        self.assertFalse(
            can_access_company(
                self.other_customer,
                self.company_a.pk,
            )
        )

    def test_inactive_user_denied(self):
        self.customer.is_active = False
        self.customer.save()

        self.assertFalse(
            can_access_company(
                self.customer,
                self.company_a.pk,
            )
        )

    def test_inactive_company_denied(self):
        self.company_a.status = Company.Status.INACTIVE
        self.company_a.save()

        self.assertFalse(
            can_access_company(
                self.customer,
                self.company_a.pk,
            )
        )

    def test_inactive_membership_denied(self):
        self.membership.is_active = False
        self.membership.save()

        self.assertFalse(
            can_access_company(
                self.customer,
                self.company_a.pk,
            )
        )

    def test_staff_customer_access_denied(self):
        CompanyMembership.objects.create(
            company=self.company_a,
            user=self.staff,
        )

        self.assertFalse(
            can_access_company(
                self.staff,
                self.company_a.pk,
            )
        )

    def test_multiple_company_access(self):
        CompanyMembership.objects.create(
            company=self.company_b,
            user=self.customer,
        )

        self.assertEqual(
            get_accessible_companies(
                self.customer
            ).count(),
            2,
        )

    def test_viewer_is_not_company_admin(self):
        self.assertFalse(
            is_company_admin(
                self.customer,
                self.company_a.pk,
            )
        )

    def test_company_admin_access(self):
        self.membership.role = (
            CompanyMembership.Role.COMPANY_ADMIN
        )
        self.membership.save()

        self.assertTrue(
            is_company_admin(
                self.customer,
                self.company_a.pk,
            )
        )

    def test_company_admin_cannot_access_other_company(self):
        self.membership.role = (
            CompanyMembership.Role.COMPANY_ADMIN
        )
        self.membership.save()

        self.assertFalse(
            is_company_admin(
                self.customer,
                self.company_b.pk,
            )
        )

    def test_require_company_access(self):
        company = require_company_access(
            self.customer,
            self.company_a.pk,
        )

        self.assertEqual(company, self.company_a)

    def test_unauthorized_company_raises_error(self):
        with self.assertRaises(PermissionDenied):
            require_company_access(
                self.customer,
                self.company_b.pk,
            )

    def test_duplicate_membership_blocked(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CompanyMembership.objects.create(
                    company=self.company_a,
                    user=self.customer,
                )

    def test_missing_company_denied(self):
        self.assertFalse(
            can_access_company(
                self.customer,
                999999,
            )
        )

    def test_empty_company_id_denied(self):
        self.assertFalse(
            can_access_company(
                self.customer,
                None,
            )
        )

    def test_company_code_normalization(self):
        self.company_a.company_code = "  cmp003  "
        self.company_a.save()
        self.company_a.refresh_from_db()

        self.assertEqual(
            self.company_a.company_code,
            "CMP003",
        )
