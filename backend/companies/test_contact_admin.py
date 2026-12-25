from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from companies.models import (
    Company,
    CompanyContact,
    CompanyContactConsent,
)

from companies.services.contact_consent import (
    change_contact_consent,
    get_eligible_recipients,
)


class ContactAdministrationTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.operator = User.objects.create_user(
            username="admin_contact_operator",
            is_staff=True,
            is_superuser=True,
        )

        cls.staff = User.objects.create_user(
            username="unprivileged_admin_staff",
            is_staff=True,
        )

        cls.company = Company.objects.create(
            company_code="ADMINCONTACT001",
            name="Admin Test Company",
            contact_person="Test Manager",
            email="company@example.com",
            phone="+12025550101",
            address="Test Address",
            city="Bengaluru",
            postal_code="560001",
        )

        cls.contact = CompanyContact.objects.create(
            company=cls.company,
            name="Test Contact",
            email="contact@example.com",
            phone_number="+12025550102",
        )

    def setUp(self):

        self.client.force_login(self.operator)

    def change_url(self):

        return reverse(
            "admin:companies_companycontact_change",
            args=[self.contact.pk],
        )

    def form_data(self, **overrides):

        data = {
            "name": self.contact.name,
            "designation": "Legal Manager",
            "email": self.contact.email,
            "phone_number": self.contact.phone_number,
            "is_active": "on",
            "notes": "",
            "_save": "Save",
        }

        data.update(overrides)

        return data

    def grant_and_verify(self):

        common = {
            "contact_id": self.contact.pk,
            "channel": "EMAIL",
            "actor": self.operator,
            "expected_destination": self.contact.email,
            "reason": "Test recorded evidence",
        }

        consent = change_contact_consent(
            **common,
            action="GRANTED",
            expected_revision=0,
            consent_text="Test authorized consent",
        )

        return change_contact_consent(
            **common,
            action="VERIFIED",
            expected_revision=consent.revision,
            verification_reference="TEST-REFERENCE",
        )

    def test_admin_contact_list(self):

        response = self.client.get(reverse(
            "admin:companies_companycontact_changelist"
        ))

        self.assertEqual(response.status_code, 200)

    def test_admin_add_contact(self):

        response = self.client.post(
            reverse("admin:companies_companycontact_add"),
            self.form_data(
                company=self.company.pk,
                name="Second Contact",
                email="second@example.com",
                phone_number="",
            ),
        )

        self.assertEqual(response.status_code, 302)

        contact = CompanyContact.objects.get(
            email="second@example.com",
        )

        self.assertEqual(
            contact.created_by_id,
            self.operator.pk,
        )

        self.assertEqual(contact.consents.count(), 0)

    def test_admin_edit_contact(self):

        response = self.client.post(
            self.change_url(),
            self.form_data(designation="Director"),
        )

        self.assertEqual(response.status_code, 302)

        self.contact.refresh_from_db()

        self.assertEqual(
            self.contact.designation,
            "Director",
        )

        self.assertEqual(
            self.contact.updated_by_id,
            self.operator.pk,
        )

    def test_admin_destination_change_invalidates(self):

        consent = self.grant_and_verify()

        response = self.client.post(
            self.change_url(),
            self.form_data(email="changed@example.com"),
        )

        self.assertEqual(response.status_code, 302)

        consent.refresh_from_db()

        self.assertEqual(consent.status, "INVALIDATED")

        self.assertEqual(
            get_eligible_recipients(self.company.pk),
            [],
        )

    def test_admin_deactivation_invalidates(self):

        consent = self.grant_and_verify()

        data = self.form_data()
        data.pop("is_active")

        response = self.client.post(
            self.change_url(),
            data,
        )

        self.assertEqual(response.status_code, 302)

        consent.refresh_from_db()
        self.contact.refresh_from_db()

        self.assertFalse(self.contact.is_active)

        self.assertEqual(consent.status, "INVALIDATED")

    def test_contact_deletion_denied(self):

        response = self.client.get(
            reverse(
                "admin:companies_companycontact_delete",
                args=[self.contact.pk],
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_consent_view_allowed(self):

        consent = self.grant_and_verify()

        response = self.client.get(
            reverse(
                "admin:companies_companycontactconsent_change",
                args=[consent.pk],
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_direct_consent_edit_denied(self):

        consent = self.grant_and_verify()

        response = self.client.post(
            reverse(
                "admin:companies_companycontactconsent_change",
                args=[consent.pk],
            ),
            {"status": "WITHDRAWN", "_save": "Save"},
        )

        self.assertEqual(response.status_code, 403)

        consent.refresh_from_db()

        self.assertEqual(consent.status, "GRANTED")

    def test_direct_consent_creation_denied(self):

        response = self.client.get(
            reverse(
                "admin:companies_companycontactconsent_add"
            )
        )

        self.assertEqual(response.status_code, 403)

    def test_history_edit_denied(self):

        consent = self.grant_and_verify()

        history = consent.history.first()

        response = self.client.post(
            reverse(
                "admin:companies_companycontactconsenthistory_change",
                args=[history.pk],
            ),
            {"reason": "Changed evidence", "_save": "Save"},
        )

        self.assertEqual(response.status_code, 403)

    def test_history_view_allowed(self):

        consent = self.grant_and_verify()

        history = consent.history.first()

        response = self.client.get(
            reverse(
                "admin:companies_companycontactconsenthistory_change",
                args=[history.pk],
            )
        )

        self.assertEqual(response.status_code, 200)

    def test_unprivileged_admin_denied(self):

        self.client.force_login(self.staff)

        response = self.client.get(
            reverse(
                "admin:companies_companycontact_changelist"
            )
        )

        self.assertEqual(response.status_code, 403)
