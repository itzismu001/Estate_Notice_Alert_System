from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from companies.models import Company, CompanyMembership
from .models import Property

ROOT = "/api/v1/"
STAFF = ROOT + "properties/"
CUSTOMER = ROOT + "customer/properties/"
COMPANIES = ROOT + "companies/"


class PortfolioTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        user = get_user_model().objects.create_user
        cls.admin = user(username="port_admin", is_staff=True, is_superuser=True)
        cls.limited = user(username="port_limited", is_staff=True)
        cls.member = user(username="port_member")
        cls.stranger = user(username="port_other")
        cls.company_data = dict(name="Example", company_code="DEMO01", contact_person="Alex",
                                email="alex@example.com", phone="0000000000", address="Demo",
                                city="Bengaluru", postal_code="560001")
        cls.company = Company.objects.create(**cls.company_data)
        cls.link = CompanyMembership.objects.create(company=cls.company, user=cls.member)
        cls.data = dict(company=cls.company.pk, project_name="Demo", property_code="P01",
                        current_owner="Example", property_type="RESIDENTIAL", district="Urban",
                        taluk="North", village="Mallathahalli", notes="internal",
                        identifiers=[dict(identifier_type="SURVEY", value="24", hissa_number="2")])

    def setUp(self):
        self.client = APIClient()
        self.client.force_login(self.admin)

    def create(self, active=False):
        response = self.client.post(STAFF, self.data, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.pk = response.data["id"]
        self.url = f"{STAFF}{self.pk}/"
        self.public = f"{CUSTOMER}{self.pk}/"
        if active:
            self.assertEqual(self.client.post(self.url + "activate/").status_code, 200)

    def test_create_company(self):
        result = self.client.post(COMPANIES, dict(self.company_data, company_code="demo02"), format="json")
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(Company.objects.get(company_code="DEMO02").created_by, self.admin)
        self.assertEqual(self.client.get(COMPANIES).data["count"], 2)

    def test_registration(self):
        self.create()
        record = Property.objects.get(pk=self.pk)
        self.assertEqual(record.created_by, self.admin)
        self.assertEqual(record.monitoring_status, "DRAFT")
        self.assertEqual(record.identifiers.get().hissa_number, "2")
        self.assertEqual(self.client.get(self.url).data["id"], self.pk)
        self.assertEqual(self.client.get(STAFF).data["count"], 1)

    def test_duplicate_identifier(self):
        data = dict(self.data, identifiers=self.data["identifiers"] * 2)
        self.assertEqual(self.client.post(STAFF, data, format="json").status_code, 400)
        self.assertFalse(Property.objects.exists())

    def test_draft_edit_and_lifecycle(self):
        self.create()
        def edit():
            return self.client.patch(self.url, {"project_name": "Edited"}, format="json")
        self.assertEqual(edit().status_code, 200)
        self.assertEqual(self.client.post(self.url + "activate/").data["monitoring_status"], "ACTIVE")
        self.assertEqual(edit().status_code, 400)
        self.assertEqual(self.client.post(self.url + "pause/").data["monitoring_status"], "PAUSED")
        self.assertEqual(edit().status_code, 200)

    def test_no_status_or_company_override(self):
        self.create()
        for key, value in (("company", 99), ("monitoring_status", "ACTIVE"), ("identifiers", [])):
            self.assertEqual(self.client.patch(self.url, {key: value}, format="json").status_code, 400)

    def test_no_identifier(self):
        self.data["identifiers"] = []
        self.create()
        self.assertEqual(self.client.post(self.url + "activate/").status_code, 400)

    def test_customer_fields(self):
        self.create(True)
        self.client.force_login(self.member)
        row = self.client.get(self.public).data
        self.assertEqual(row["property_code"], "P01")
        self.assertFalse({"notes", "previous_owner", "sale_deed_number", "content"} & set(row))
        self.assertEqual(self.client.post(CUSTOMER).status_code, 405)
        self.assertEqual(self.client.post(self.url+"pause/").status_code, 403)

    def test_hidden_drafts(self):
        self.create()
        self.client.force_login(self.member)
        self.assertEqual(self.client.get(self.public).status_code, 404)

    def test_other_company(self):
        self.create(True)
        other = Company.objects.create(**dict(self.company_data, company_code="DEMO02"))
        CompanyMembership.objects.create(company=other, user=self.stranger)
        self.client.force_login(self.stranger)
        self.assertEqual(self.client.get(CUSTOMER).data["count"], 0)
        self.assertEqual(self.client.get(self.public).status_code, 404)

    def test_revoked_access(self):
        self.create(True)
        self.client.force_login(self.member)
        self.link.is_active = False
        self.link.save()
        self.assertEqual(self.client.get(self.public).status_code, 404)

    def test_permissions(self):
        self.client.logout()
        for url in [CUSTOMER, STAFF, COMPANIES]:
            self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_login(self.limited)
        self.assertEqual(self.client.get(STAFF).status_code, 403)
        self.assertEqual(self.client.post(STAFF, self.data, format="json").status_code, 403)

    def test_csrf(self):
        client = APIClient(enforce_csrf_checks=True)
        client.force_login(self.admin)
        self.assertEqual(client.post(STAFF, self.data, format="json").status_code, 403)
