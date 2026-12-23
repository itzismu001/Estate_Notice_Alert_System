from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone

from companies.models import Company, CompanyMembership
from properties.models import Property, PropertyIdentifier

from properties.services.access import (
    get_accessible_properties,
    can_access_property,
    require_property_access,
    get_monitorable_properties,
)

from properties.services.monitoring import (
    activate_property_monitoring,
    pause_property_monitoring,
)

User = get_user_model()


class PropertyRegistrationTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        cls.company = Company.objects.create(
            name="Skyline Developers",
            company_code="CMP001",
            contact_person="Ravi",
            email="ravi@example.com",
            phone="0000000000",
            address="Whitefield",
            city="Bengaluru",
            postal_code="560066",
        )

        cls.company_b = Company.objects.create(
            name="ABC Builders",
            company_code="CMP002",
            contact_person="Arjun",
            email="arjun@example.com",
            phone="0000000001",
            address="Electronic City",
            city="Bengaluru",
            postal_code="560100",
        )

        cls.customer = User.objects.create_user(
            username="property_customer"
        )

        cls.outsider = User.objects.create_user(
            username="other_customer"
        )

        cls.membership = CompanyMembership.objects.create(
            company=cls.company,
            user=cls.customer,
        )

        cls.record = Property.objects.create(
            company=cls.company,
            property_code="PROP001",
            project_name="Skyline Green Meadows",
            property_type="RESIDENTIAL",
            current_owner="Skyline Developers",
            district="Bengaluru Urban",
            taluk="Bengaluru North",
            hobli="Yeshwanthpur",
            village="Mallathahalli",
        )

    def add_identifier(self):
        return PropertyIdentifier.objects.create(
            property=self.record,
            identifier_type="SURVEY",
            value="24",
            hissa_number="2",
        )

    def test_property_creation(self):
        self.assertEqual(Property.objects.count(), 1)

    def test_default_monitoring_draft(self):
        self.assertEqual(
            self.record.monitoring_status,
            "DRAFT",
        )

    def test_company_relationship(self):
        self.assertEqual(
            self.company.properties.count(),
            1,
        )

    def test_property_code_normalization(self):
        self.record.property_code = "  prop002  "
        self.record.save()
        self.assertEqual(
            self.record.property_code,
            "PROP002",
        )

    def test_multiple_identifiers(self):
        self.add_identifier()

        PropertyIdentifier.objects.create(
            property=self.record,
            identifier_type="SITE",
            value="3",
        )

        self.assertEqual(
            self.record.identifiers.count(),
            2,
        )

    def test_duplicate_identifier_rejected(self):
        self.add_identifier()

        with self.assertRaises(ValidationError):
            self.add_identifier()

    def test_same_survey_different_hissa(self):
        self.add_identifier()

        PropertyIdentifier.objects.create(
            property=self.record,
            identifier_type="SURVEY",
            value="24",
            hissa_number="3",
        )

        self.assertEqual(
            self.record.identifiers.count(),
            2,
        )

    def test_empty_identifier_rejected(self):
        with self.assertRaises(ValidationError):
            PropertyIdentifier.objects.create(
                property=self.record,
                identifier_type="SITE",
                value="   ",
            )

    def test_invalid_hissa_rejected(self):
        with self.assertRaises(ValidationError):
            PropertyIdentifier.objects.create(
                property=self.record,
                identifier_type="SITE",
                value="12",
                hissa_number="2",
            )

    def test_negative_area_rejected(self):
        self.record.land_extent = Decimal("-2")
        self.record.area_unit = "ACRE"

        with self.assertRaises(ValidationError):
            self.record.save()

    def test_area_without_unit_rejected(self):
        self.record.land_extent = Decimal("2")

        with self.assertRaises(ValidationError):
            self.record.save()

    def test_unit_without_area_rejected(self):
        self.record.area_unit = "ACRE"

        with self.assertRaises(ValidationError):
            self.record.save()

    def test_valid_land_area(self):
        self.record.land_extent = Decimal("2.5")
        self.record.area_unit = "ACRE"
        self.record.save()

        self.record.refresh_from_db()

        self.assertEqual(
            self.record.land_extent,
            Decimal("2.5"),
        )

    def test_future_purchase_date_rejected(self):
        self.record.purchase_date = (
            timezone.localdate() + timedelta(days=1)
        )

        with self.assertRaises(ValidationError):
            self.record.save()

    def test_future_registration_date_rejected(self):
        self.record.registration_date = (
            timezone.localdate() + timedelta(days=1)
        )

        with self.assertRaises(ValidationError):
            self.record.save()

    def test_company_deletion_protected(self):
        self.membership.delete()

        with self.assertRaises(ProtectedError):
            self.company.delete()

    def test_activation_without_identifier_rejected(self):
        with self.assertRaises(ValidationError):
            activate_property_monitoring(self.record.pk)

    def test_activation_with_identifier(self):
        self.add_identifier()

        record = activate_property_monitoring(
            self.record.pk
        )

        self.assertEqual(
            record.monitoring_status,
            "ACTIVE",
        )

    def test_inactive_company_activation_rejected(self):
        self.add_identifier()

        self.company.status = "INACTIVE"
        self.company.save()

        with self.assertRaises(ValidationError):
            activate_property_monitoring(self.record.pk)

    def test_missing_location_activation_rejected(self):
        self.add_identifier()

        self.record.village = ""
        self.record.locality = ""
        self.record.save()

        with self.assertRaises(ValidationError):
            activate_property_monitoring(self.record.pk)

    def test_pause_monitoring(self):
        self.add_identifier()

        activate_property_monitoring(self.record.pk)

        record = pause_property_monitoring(
            self.record.pk
        )

        self.assertEqual(
            record.monitoring_status,
            "PAUSED",
        )

    def test_archived_activation_rejected(self):
        self.add_identifier()

        self.record.monitoring_status = "ARCHIVED"
        self.record.save()

        with self.assertRaises(ValidationError):
            activate_property_monitoring(self.record.pk)

    def test_authorized_customer_access(self):
        self.assertTrue(
            can_access_property(
                self.customer,
                self.record.pk,
            )
        )

    def test_cross_company_access_denied(self):
        CompanyMembership.objects.create(
            user=self.outsider,
            company=self.company_b,
        )

        self.assertFalse(
            can_access_property(
                self.outsider,
                self.record.pk,
            )
        )

    def test_unauthorized_access_raises_error(self):
        with self.assertRaises(PermissionDenied):
            require_property_access(
                self.outsider,
                self.record.pk,
            )

    def test_anonymous_access_denied(self):
        self.assertEqual(
            get_accessible_properties(
                AnonymousUser()
            ).count(),
            0,
        )

    def test_inactive_membership_denied(self):
        self.membership.is_active = False
        self.membership.save()

        self.assertFalse(
            can_access_property(
                self.customer,
                self.record.pk,
            )
        )

    def test_draft_excluded_from_monitoring(self):
        self.add_identifier()

        self.assertEqual(
            get_monitorable_properties().count(),
            0,
        )

    def test_active_property_included(self):
        self.add_identifier()

        activate_property_monitoring(self.record.pk)

        self.assertEqual(
            get_monitorable_properties().count(),
            1,
        )

    def test_paused_property_excluded(self):
        self.add_identifier()

        activate_property_monitoring(self.record.pk)
        pause_property_monitoring(self.record.pk)

        self.assertEqual(
            get_monitorable_properties().count(),
            0,
        )

    def test_inactive_company_excluded(self):
        self.add_identifier()

        activate_property_monitoring(self.record.pk)

        self.company.status = "INACTIVE"
        self.company.save()

        self.assertEqual(
            get_monitorable_properties().count(),
            0,
        )

    def test_multiple_identifiers_no_duplicate_monitoring(self):
        self.add_identifier()

        PropertyIdentifier.objects.create(
            property=self.record,
            identifier_type="SITE",
            value="3",
        )

        activate_property_monitoring(self.record.pk)

        self.assertEqual(
            get_monitorable_properties().count(),
            1,
        )
