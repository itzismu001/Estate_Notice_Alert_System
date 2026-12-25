from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from companies.models import Company, CompanyContact


class CompanyContactTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.company = Company.objects.create(
            company_code="CMP-CONTACT-01",
            name="Skyline Test Developers",
            contact_person="Test Manager",
            email="company@example.com",
            phone="+919876543210",
            address="Test Address",
            city="Bengaluru",
            postal_code="560001",
        )

        cls.other_company = Company.objects.create(
            company_code="CMP-CONTACT-02",
            name="Other Test Company",
            contact_person="Test Manager",
            email="other@example.com",
            phone="+919876543211",
            address="Test Address",
            city="Bengaluru",
            postal_code="560002",
        )

    def make_contact(self, **kwargs):

        data = {
            "company": self.company,
            "name": "Test Contact",
            "designation": "Legal Manager",
            "email": "contact@example.com",
        }

        data.update(kwargs)

        return CompanyContact.objects.create(**data)

    def test_email_only_contact(self):

        contact = self.make_contact()

        self.assertTrue(contact.is_active)
        self.assertEqual(contact.phone_number, "")

    def test_whatsapp_only_contact(self):

        contact = self.make_contact(
            email="",
            phone_number="+919876543212",
        )

        self.assertEqual(
            contact.phone_number,
            "+919876543212",
        )

    def test_both_destinations(self):

        contact = self.make_contact(
            phone_number="+919876543212",
        )

        self.assertTrue(contact.email)
        self.assertTrue(contact.phone_number)

    def test_missing_destinations_rejected(self):

        with self.assertRaises(ValidationError):
            self.make_contact(
                email="",
                phone_number="",
            )

    def test_invalid_email_rejected(self):

        with self.assertRaises(ValidationError):
            self.make_contact(email="invalid-email")

    def test_invalid_phone_rejected(self):

        for number in [
            "9876543210",
            "+91ABC12345",
            "123",
            "+01234567890",
        ]:
            with self.subTest(number=number):
                with self.assertRaises(ValidationError):
                    self.make_contact(phone_number=number)

    def test_name_required(self):

        with self.assertRaises(ValidationError):
            self.make_contact(name="   ")

    def test_normalization(self):

        contact = self.make_contact(
            name="  Test Contact  ",
            email="  CONTACT@EXAMPLE.COM  ",
        )

        self.assertEqual(contact.name, "Test Contact")
        self.assertEqual(
            contact.email,
            "contact@example.com",
        )

    def test_duplicate_email_rejected(self):

        self.make_contact()

        with self.assertRaises(ValidationError):
            self.make_contact(
                email="CONTACT@EXAMPLE.COM",
            )

    def test_duplicate_phone_rejected(self):

        self.make_contact(
            phone_number="+919876543212",
        )

        with self.assertRaises(ValidationError):
            self.make_contact(
                email="second@example.com",
                phone_number="+919876543212",
            )

    def test_multiple_contacts(self):

        self.make_contact()

        self.make_contact(
            name="Second Contact",
            email="second@example.com",
        )

        self.assertEqual(
            self.company.contacts.count(),
            2,
        )

    def test_same_email_in_different_companies(self):

        self.make_contact()

        self.make_contact(
            company=self.other_company,
        )

        self.assertEqual(
            CompanyContact.objects.count(),
            2,
        )

    def test_inactive_contact(self):

        contact = self.make_contact()

        contact.is_active = False
        contact.save()

        contact.refresh_from_db()

        self.assertFalse(contact.is_active)

    def test_database_destination_constraint(self):

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CompanyContact.objects.bulk_create([
                    CompanyContact(
                        company=self.company,
                        name="Invalid Contact",
                    ),
                ])

    def test_database_duplicate_email_constraint(self):

        self.make_contact()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CompanyContact.objects.bulk_create([
                    CompanyContact(
                        company=self.company,
                        name="Duplicate Contact",
                        email="CONTACT@EXAMPLE.COM",
                    ),
                ])
