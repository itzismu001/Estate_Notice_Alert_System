from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command

from rest_framework.test import APITestCase

from companies.models import (
    Company,
    CompanyContact,
    CompanyContactConsent,
)

from companies.services.internal_roles import (
    MANAGER_GROUP,
    EMPLOYEE_GROUP,
)


class RoleBusinessAPITests(APITestCase):

    companies_url = "/api/v1/internal/companies/"
    contacts_url = "/api/v1/internal/contacts/"

    @classmethod
    def setUpTestData(cls):
        call_command(
            "setup_internal_roles",
            apply=True,
            stdout=StringIO(),
        )

        User = get_user_model()

        cls.manager = User.objects.create_user(
            username="business_manager",
            is_staff=True,
        )

        cls.employee = User.objects.create_user(
            username="business_employee",
            is_staff=True,
        )

        cls.unassigned = User.objects.create_user(
            username="business_unassigned",
            is_staff=True,
        )

        cls.manager.groups.add(
            Group.objects.get(name=MANAGER_GROUP)
        )

        cls.employee.groups.add(
            Group.objects.get(name=EMPLOYEE_GROUP)
        )

        cls.company = Company.objects.create(
            company_code="ROLE001",
            name="Skyline Developers",
            contact_person="Test Manager",
            email="company@example.com",
            phone="+12025550101",
            address="Test Address",
            city="Bengaluru",
            postal_code="560001",
        )

        cls.contact = CompanyContact.objects.create(
            company=cls.company,
            name="Legal Contact",
            email="legal@example.com",
            phone_number="+12025550102",
        )

    def company_payload(self):
        return {
            "company_code": "ROLE002",
            "name": "Green Meadows Developers",
            "contact_person": "Test Manager",
            "email": "green@example.com",
            "phone": "+12025550103",
            "address": "Test Address",
            "city": "Bengaluru",
            "postal_code": "560001",
        }

    def contact_payload(self):
        return {
            "company": self.company.pk,
            "name": "New Contact",
            "email": "new@example.com",
            "designation": "Legal Manager",
        }

    def company_detail(self):
        return f"{self.companies_url}{self.company.pk}/"

    def contact_detail(self):
        return f"{self.contacts_url}{self.contact.pk}/"

    def consent_payload(self, action="GRANTED", revision=0):
        return {
            "channel": "EMAIL",
            "action": action,
            "expected_revision": revision,
            "expected_destination": self.contact.email,
            "reason": "Test consent decision",
            "consent_text": "Test authorized consent",
            "verification_reference": "TEST-EVIDENCE",
        }

    def add_direct_permissions(self, user, *codenames):
        for codename in codenames:
            user.user_permissions.add(
                Permission.objects.get(
                    content_type__app_label="companies",
                    codename=codename,
                )
            )

    def test_employee_views_companies_and_contacts(self):
        self.client.force_login(self.employee)

        self.assertEqual(
            self.client.get(self.companies_url).status_code,
            200,
        )

        self.assertEqual(
            self.client.get(self.contacts_url).status_code,
            200,
        )

    def test_employee_company_creation_denied(self):
        self.client.force_login(self.employee)

        response = self.client.post(
            self.companies_url,
            self.company_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(Company.objects.count(), 1)

    def test_employee_direct_company_permission_denied(self):
        self.add_direct_permissions(
            self.employee,
            "change_company",
        )

        self.client.force_login(self.employee)

        response = self.client.patch(
            self.company_detail(),
            {"name": "Unauthorized Change"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.company.refresh_from_db()
        self.assertEqual(
            self.company.name,
            "Skyline Developers",
        )

    def test_employee_contact_creation_denied(self):
        self.client.force_login(self.employee)

        response = self.client.post(
            self.contacts_url,
            self.contact_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_employee_contact_update_denied(self):
        self.client.force_login(self.employee)

        response = self.client.patch(
            self.contact_detail(),
            {"name": "Unauthorized Contact"},
            format="json",
        )

        self.assertEqual(response.status_code, 403)

    def test_manager_company_creation_allowed(self):
        self.client.force_login(self.manager)

        response = self.client.post(
            self.companies_url,
            self.company_payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code, 201, response.data
        )

        company = Company.objects.get(
            company_code="ROLE002"
        )

        self.assertEqual(company.created_by, self.manager)

    def test_manager_company_update_allowed(self):
        self.client.force_login(self.manager)

        response = self.client.patch(
            self.company_detail(),
            {"name": "Skyline Updated"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

    def test_manager_contact_creation_allowed(self):
        self.client.force_login(self.manager)

        response = self.client.post(
            self.contacts_url,
            self.contact_payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code, 201, response.data
        )

    def test_manager_contact_update_allowed(self):
        self.client.force_login(self.manager)

        response = self.client.patch(
            self.contact_detail(),
            {"designation": "Senior Legal Manager"},
            format="json",
        )

        self.assertEqual(response.status_code, 200)

    def test_manager_grants_and_verifies_consent(self):
        self.client.force_login(self.manager)

        url = self.contact_detail() + "consent-actions/"

        response = self.client.post(
            url,
            self.consent_payload(),
            format="json",
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

        consent = CompanyContactConsent.objects.get(
            contact=self.contact,
            channel="EMAIL",
        )

        response = self.client.post(
            url,
            self.consent_payload(
                "VERIFIED", consent.revision
            ),
            format="json",
        )

        self.assertEqual(
            response.status_code, 200, response.data
        )

    def test_employee_direct_consent_permissions_denied(self):
        self.add_direct_permissions(
            self.employee,
            "view_companycontactconsent",
            "add_companycontactconsent",
            "change_companycontactconsent",
        )

        self.client.force_login(self.employee)

        response = self.client.post(
            self.contact_detail() + "consent-actions/",
            self.consent_payload(),
            format="json",
        )

        self.assertEqual(response.status_code, 403)

        self.assertFalse(
            CompanyContactConsent.objects.filter(
                contact=self.contact
            ).exists()
        )

    def test_manager_cannot_permanently_delete(self):
        self.client.force_login(self.manager)

        self.assertIn(
            self.client.delete(
                self.company_detail()
            ).status_code,
            [403, 405],
        )

        self.assertIn(
            self.client.delete(
                self.contact_detail()
            ).status_code,
            [403, 405],
        )

        self.assertTrue(
            Company.objects.filter(pk=self.company.pk).exists()
        )

        self.assertTrue(
            CompanyContact.objects.filter(
                pk=self.contact.pk
            ).exists()
        )

    def test_unassigned_staff_direct_permissions_denied(self):
        self.add_direct_permissions(
            self.unassigned,
            "view_company",
            "view_companycontact",
        )

        self.client.force_login(self.unassigned)

        self.assertEqual(
            self.client.get(self.companies_url).status_code,
            403,
        )

        self.assertEqual(
            self.client.get(self.contacts_url).status_code,
            403,
        )

    def test_role_revocation_blocks_existing_session(self):
        self.client.force_login(self.manager)

        self.assertEqual(
            self.client.get(self.companies_url).status_code,
            200,
        )

        self.manager.groups.clear()

        self.assertEqual(
            self.client.get(self.companies_url).status_code,
            403,
        )
