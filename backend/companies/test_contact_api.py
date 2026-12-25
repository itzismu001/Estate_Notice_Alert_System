from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from companies.services.internal_roles import MANAGER_GROUP

from rest_framework.test import APITestCase, APIClient

from companies.models import (
    Company,
    CompanyContact,
    CompanyContactConsent,
)

from companies.services.contact_consent import (
    get_eligible_recipients,
)


class ContactAPITests(APITestCase):

    base = "/api/v1/internal/contacts/"

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.operator = User.objects.create_user(
            username="contact_api_operator",
            is_staff=True,
            is_superuser=True,
        )

        cls.customer = User.objects.create_user(
            username="contact_api_customer",
        )

        cls.staff = User.objects.create_user(
            username="contact_api_staff",
            is_staff=True,
        )

        group, _ = Group.objects.get_or_create(
            name=MANAGER_GROUP
        )

        cls.staff.groups.add(group)

        cls.company = Company.objects.create(
            company_code="APICONTACT001",
            name="API Test Company",
            contact_person="Test Manager",
            email="company@example.com",
            phone="+12025550101",
            address="Test Address",
            city="Bengaluru",
            postal_code="560001",
        )

        cls.other_company = Company.objects.create(
            company_code="APICONTACT002",
            name="Other API Company",
            contact_person="Other Manager",
            email="other@example.com",
            phone="+12025550103",
            address="Test Address",
            city="Bengaluru",
            postal_code="560002",
        )

        cls.contact = CompanyContact.objects.create(
            company=cls.company,
            name="Test Contact",
            email="contact@example.com",
            phone_number="+12025550102",
        )

    def setUp(self):

        self.client.force_authenticate(self.operator)

    def detail(self):

        return f"{self.base}{self.contact.pk}/"

    def contact_data(self, **overrides):

        data = {
            "company": self.company.pk,
            "name": "New Legal Manager",
            "email": "new@example.com",
            "designation": "Legal Manager",
        }

        data.update(overrides)

        return data

    def consent_action(self, action, **overrides):

        consent = CompanyContactConsent.objects.filter(
            contact=self.contact,
            channel="EMAIL",
        ).first()

        data = {
            "channel": "EMAIL",
            "action": action,
            "expected_revision": (
                consent.revision if consent else 0
            ),
            "expected_destination": self.contact.email,
            "reason": "Test consent decision",
            "consent_text": "Test authorized consent",
            "verification_reference": "TEST-EVIDENCE",
        }

        data.update(overrides)

        return self.client.post(
            self.detail() + "consent-actions/",
            data,
            format="json",
        )

    def grant_and_verify(self):

        response = self.consent_action("GRANTED")
        self.assertEqual(response.status_code, 200)

        response = self.consent_action("VERIFIED")
        self.assertEqual(response.status_code, 200)

        return response

    def assign_permissions(self, *codenames):

        for codename in codenames:

            permission = Permission.objects.get(
                content_type__app_label="companies",
                codename=codename,
            )

            self.staff.user_permissions.add(permission)

        self.staff = get_user_model().objects.get(
            pk=self.staff.pk,
        )

    def test_anonymous_denied(self):

        self.client.force_authenticate(user=None)

        response = self.client.get(self.base)

        self.assertEqual(response.status_code, 403)

    def test_customer_denied(self):

        self.client.force_authenticate(self.customer)

        response = self.client.get(self.base)

        self.assertEqual(response.status_code, 403)

    def test_unprivileged_staff_denied(self):

        self.client.force_authenticate(self.staff)

        response = self.client.get(self.base)

        self.assertEqual(response.status_code, 403)

    def test_operator_list(self):

        response = self.client.get(self.base)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_read_only_staff_access(self):

        self.assign_permissions(
            "view_company",
            "view_companycontact",
        )

        self.client.force_authenticate(self.staff)

        self.assertEqual(
            self.client.get(self.base).status_code,
            200,
        )

        self.assertEqual(
            self.client.post(
                self.base,
                self.contact_data(),
                format="json",
            ).status_code,
            403,
        )

    def test_company_filter(self):

        response = self.client.get(
            self.base,
            {"company_id": self.company.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_other_company_filter(self):

        response = self.client.get(
            self.base,
            {"company_id": self.other_company.pk},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_invalid_company_filter(self):

        response = self.client.get(
            self.base,
            {"company_id": "invalid"},
        )

        self.assertEqual(response.status_code, 400)

    def test_contact_search(self):

        response = self.client.get(
            self.base,
            {"search": "Test Contact"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)

    def test_contact_creation(self):

        response = self.client.post(
            self.base,
            self.contact_data(),
            format="json",
        )

        self.assertEqual(response.status_code, 201, response.data)

        contact = CompanyContact.objects.get(
            pk=response.data["id"],
        )

        self.assertEqual(
            contact.created_by_id,
            self.operator.pk,
        )

        self.assertEqual(
            contact.updated_by_id,
            self.operator.pk,
        )

        self.assertEqual(contact.consents.count(), 0)

    def test_missing_destinations(self):

        response = self.client.post(
            self.base,
            self.contact_data(
                email="",
                phone_number="",
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_phone(self):

        response = self.client.post(
            self.base,
            self.contact_data(
                phone_number="9876543210",
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_duplicate_email(self):

        response = self.client.post(
            self.base,
            self.contact_data(
                email=self.contact.email,
            ),
            format="json",
        )

        self.assertIn(response.status_code, [400, 409])

    def test_audit_field_tampering(self):

        response = self.client.post(
            self.base,
            self.contact_data(
                created_by=self.customer.pk,
            ),
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_contact_update(self):

        response = self.client.patch(
            self.detail(),
            {"designation": "Director"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.contact.refresh_from_db()

        self.assertEqual(
            self.contact.designation,
            "Director",
        )

    def test_company_reassignment_rejected(self):

        response = self.client.patch(
            self.detail(),
            {"company": self.other_company.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 400)

    def test_hard_delete_disabled(self):

        response = self.client.delete(self.detail())

        self.assertEqual(response.status_code, 405)

        self.assertTrue(
            CompanyContact.objects.filter(
                pk=self.contact.pk,
            ).exists()
        )

    def test_consent_list(self):

        response = self.client.get(
            self.detail() + "consents/",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_consent_requires_separate_permission(self):

        self.assign_permissions(
            "view_company",
            "view_companycontact",
        )

        self.client.force_authenticate(self.staff)

        response = self.client.get(
            self.detail() + "consents/",
        )

        self.assertEqual(response.status_code, 403)

    def test_new_consent_requires_add_permission(self):

        self.assign_permissions(
            "view_company",
            "view_companycontact",
            "view_companycontactconsent",
            "change_companycontactconsent",
        )

        self.client.force_authenticate(self.staff)

        response = self.consent_action("GRANTED")

        self.assertEqual(response.status_code, 403)

        self.assertEqual(
            CompanyContactConsent.objects.count(),
            0,
        )

    def test_complete_consent_workflow(self):

        self.grant_and_verify()

        recipients = get_eligible_recipients(
            self.company.pk,
        )

        self.assertEqual(len(recipients), 1)

        response = self.consent_action("WITHDRAWN")

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            get_eligible_recipients(self.company.pk),
            [],
        )

    def test_stale_revision_returns_conflict(self):

        response = self.consent_action("GRANTED")
        self.assertEqual(response.status_code, 200)

        response = self.consent_action(
            "VERIFIED",
            expected_revision=0,
        )

        self.assertEqual(response.status_code, 409)

    def test_direct_status_tampering(self):

        response = self.consent_action(
            "GRANTED",
            status="GRANTED",
        )

        self.assertEqual(response.status_code, 400)

    def test_contact_change_invalidates_consent(self):

        self.grant_and_verify()

        response = self.client.patch(
            self.detail(),
            {"email": "changed@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

        self.assertEqual(
            get_eligible_recipients(self.company.pk),
            [],
        )

    def test_consent_history_api(self):

        self.grant_and_verify()

        response = self.client.get(
            self.detail() + "consent-history/",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)

    def test_history_requires_permission(self):

        self.assign_permissions(
            "view_company",
            "view_companycontact",
            "view_companycontactconsent",
        )

        self.client.force_authenticate(self.staff)

        response = self.client.get(
            self.detail() + "consent-history/",
        )

        self.assertEqual(response.status_code, 403)

    def test_missing_csrf_token_rejected(self):

        client = APIClient(enforce_csrf_checks=True)

        client.force_login(self.operator)

        response = client.post(
            self.base,
            self.contact_data(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_valid_csrf_token_accepted(self):

        client = APIClient(enforce_csrf_checks=True)

        client.force_login(self.operator)

        csrf = client.get(
            "/api/v1/internal/auth/csrf/",
        )

        self.assertEqual(csrf.status_code, 200)

        response = client.post(
            self.base,
            self.contact_data(),
            format="json",
            HTTP_X_CSRFTOKEN=csrf.data["csrf_token"],
        )

        self.assertEqual(response.status_code, 201, response.data)
