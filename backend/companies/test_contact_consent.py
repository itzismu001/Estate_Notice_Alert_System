from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from companies.models import (
    Company,
    CompanyContact,
    CompanyContactConsent as Consent,
    CompanyContactConsentHistory as History,
)

from companies.services.contact_consent import (
    ConsentConflict,
    change_contact_consent,
    get_eligible_recipients,
    update_company_contact,
)


class ContactConsentTests(TestCase):

    @classmethod
    def setUpTestData(cls):

        User = get_user_model()

        cls.operator = User.objects.create_user(
            username="test_operator",
            is_staff=True,
            is_superuser=True,
        )

        cls.customer = User.objects.create_user(
            username="test_customer",
        )

        cls.staff = User.objects.create_user(
            username="unprivileged_staff",
            is_staff=True,
        )

        cls.company = Company.objects.create(
            company_code="CONSENT001",
            name="Test Developers",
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

    def change(
        self,
        action,
        channel="EMAIL",
        **overrides,
    ):

        self.contact.refresh_from_db()

        existing = Consent.objects.filter(
            contact=self.contact,
            channel=channel,
        ).first()

        destination = (
            self.contact.email
            if channel == "EMAIL"
            else self.contact.phone_number
        )

        data = {
            "contact_id": self.contact.pk,
            "channel": channel,
            "action": action,
            "actor": self.operator,
            "expected_revision": (
                existing.revision if existing else 0
            ),
            "expected_destination": destination,
            "reason": "Test consent operation",
            "consent_text": "Test authorized consent evidence",
            "verification_reference": "TEST-VERIFICATION",
        }

        data.update(overrides)

        return change_contact_consent(**data)

    def eligible(self):

        return get_eligible_recipients(self.company.pk)

    def grant_and_verify(self, channel="EMAIL"):

        self.change("GRANTED", channel)

        return self.change("VERIFIED", channel)

    def update_contact(self, **changes):

        return update_company_contact(
            contact_id=self.contact.pk,
            actor=self.operator,
            changes=changes,
        )

    def test_contact_alone_not_eligible(self):

        self.assertEqual(self.eligible(), [])

    def test_grant_without_verification(self):

        self.change("GRANTED")

        self.assertEqual(self.eligible(), [])

    def test_verification_without_consent(self):

        self.change("VERIFIED")

        self.assertEqual(self.eligible(), [])

    def test_granted_and_verified(self):

        consent = self.grant_and_verify()

        result = self.eligible()

        self.assertEqual(len(result), 1)

        self.assertEqual(result[0]["channel"], "EMAIL")

        self.assertEqual(
            result[0]["consent_revision"],
            consent.revision,
        )

        self.assertEqual(
            result[0]["recipient_address"],
            self.contact.email,
        )

    def test_verification_before_grant(self):

        self.change("VERIFIED")
        self.change("GRANTED")

        self.assertEqual(len(self.eligible()), 1)

    def test_independent_channels(self):

        self.grant_and_verify("EMAIL")
        self.grant_and_verify("WHATSAPP")

        self.change("WITHDRAWN", "EMAIL")

        self.assertEqual(
            [item["channel"] for item in self.eligible()],
            ["WHATSAPP"],
        )

    def test_withdrawal_blocks_recipient(self):

        self.grant_and_verify()

        consent = self.change("WITHDRAWN")

        self.assertEqual(consent.status, "WITHDRAWN")
        self.assertIsNotNone(consent.withdrawn_at)
        self.assertIsNone(consent.verified_at)
        self.assertEqual(self.eligible(), [])

    def test_regrant_requires_new_verification(self):

        self.grant_and_verify()

        self.change("WITHDRAWN")
        self.change("GRANTED")

        self.assertEqual(self.eligible(), [])

        self.change("VERIFIED")

        self.assertEqual(len(self.eligible()), 1)

    def test_verification_revocation(self):

        self.grant_and_verify()

        self.change("VERIFICATION_REVOKED")

        self.assertEqual(self.eligible(), [])

    def test_stale_revision_rejected(self):

        consent = self.change("GRANTED")

        with self.assertRaises(ConsentConflict):
            self.change(
                "VERIFIED",
                expected_revision=consent.revision - 1,
            )

        consent.refresh_from_db()

        self.assertIsNone(consent.verified_at)

    def test_incorrect_destination_rejected(self):

        with self.assertRaises(ConsentConflict):
            self.change(
                "GRANTED",
                expected_destination="wrong@example.com",
            )

        self.assertEqual(Consent.objects.count(), 0)

    def test_nonstaff_denied(self):

        with self.assertRaises(PermissionError):
            self.change("GRANTED", actor=self.customer)

    def test_unprivileged_staff_denied(self):

        with self.assertRaises(PermissionError):
            self.change("GRANTED", actor=self.staff)

    def test_channel_without_destination(self):

        self.update_contact(phone_number="")

        with self.assertRaises(ValidationError):
            self.change("GRANTED", "WHATSAPP")

    def test_inactive_contact_cannot_grant(self):

        self.update_contact(is_active=False)

        with self.assertRaises(ValidationError):
            self.change("GRANTED")

    def test_inactive_company_blocks_delivery(self):

        self.grant_and_verify()

        self.company.status = Company.Status.INACTIVE
        self.company.save()

        self.assertEqual(self.eligible(), [])

    def test_inactive_company_cannot_verify(self):

        self.change("GRANTED")

        self.company.status = Company.Status.INACTIVE
        self.company.save()

        with self.assertRaises(ValidationError):
            self.change("VERIFIED")

    def test_phone_change_invalidates_whatsapp_only(self):

        self.grant_and_verify("EMAIL")
        whatsapp = self.grant_and_verify("WHATSAPP")

        self.update_contact(
            phone_number="+12025550103",
        )

        whatsapp.refresh_from_db()

        self.assertEqual(whatsapp.status, "INVALIDATED")

        self.assertEqual(
            [item["channel"] for item in self.eligible()],
            ["EMAIL"],
        )

    def test_destination_reversion_does_not_restore(self):

        self.grant_and_verify()

        self.update_contact(email="new@example.com")

        self.update_contact(email="contact@example.com")

        self.assertEqual(self.eligible(), [])

    def test_contact_name_change_invalidates(self):

        self.grant_and_verify()

        self.update_contact(name="New Contact")

        self.assertEqual(self.eligible(), [])

    def test_reactivation_does_not_restore_consent(self):

        self.grant_and_verify()

        self.update_contact(is_active=False)
        self.update_contact(is_active=True)

        self.assertEqual(self.eligible(), [])

    def test_unaudited_consent_blocked(self):

        Consent.objects.create(
            contact=self.contact,
            channel="EMAIL",
            destination=self.contact.email,
            status="GRANTED",
            consent_text="Test consent",
            consented_at=timezone.now(),
            verified_at=timezone.now(),
            verification_reference="TEST-REFERENCE",
        )

        self.assertEqual(self.eligible(), [])

    def test_tampered_consent_blocked(self):

        consent = self.grant_and_verify()

        Consent.objects.filter(pk=consent.pk).update(
            verification_reference="CHANGED-REFERENCE",
        )

        self.assertEqual(self.eligible(), [])

    def test_company_reassignment_denied(self):

        with self.assertRaises(ValidationError):
            self.update_contact(company_id=999)

    def test_missing_reason_rejected(self):

        with self.assertRaises(ValidationError):
            self.change("GRANTED", reason="")

        self.assertEqual(Consent.objects.count(), 0)

    def test_missing_verification_evidence_rolls_back(self):

        with self.assertRaises(ValidationError):
            self.change(
                "VERIFIED",
                verification_reference="",
            )

        self.assertEqual(Consent.objects.count(), 0)
        self.assertEqual(History.objects.count(), 0)

    def test_duplicate_grant_rejected(self):

        self.change("GRANTED")

        with self.assertRaises(ConsentConflict):
            self.change("GRANTED")

    def test_complete_audit_history(self):

        consent = self.grant_and_verify()

        self.change("WITHDRAWN")

        actions = list(
            consent.history.order_by("revision")
            .values_list("action", flat=True)
        )

        self.assertEqual(
            actions,
            [
                "CREATED",
                "GRANTED",
                "VERIFIED",
                "WITHDRAWN",
            ],
        )

        self.assertEqual(
            list(
                consent.history.order_by("revision")
                .values_list("actor_id", flat=True)
            ),
            [self.operator.pk] * 4,
        )

    def revalidate(self, snapshot):

        from companies.services.contact_consent import (
            revalidate_recipient,
        )

        return revalidate_recipient(**snapshot)

    def test_valid_recipient_snapshot(self):

        self.grant_and_verify()

        snapshot = self.eligible()[0]

        self.assertTrue(self.revalidate(snapshot))

    def test_snapshot_after_withdrawal(self):

        self.grant_and_verify()

        snapshot = self.eligible()[0]

        self.change("WITHDRAWN")

        self.assertFalse(self.revalidate(snapshot))

    def test_snapshot_after_regrant(self):

        self.grant_and_verify()

        old_snapshot = self.eligible()[0]

        self.change("WITHDRAWN")
        self.grant_and_verify()

        self.assertFalse(self.revalidate(old_snapshot))

        self.assertTrue(
            self.revalidate(self.eligible()[0])
        )

    def test_snapshot_after_destination_change(self):

        self.grant_and_verify()

        snapshot = self.eligible()[0]

        self.update_contact(email="new@example.com")

        self.assertFalse(self.revalidate(snapshot))

    def test_snapshot_wrong_company(self):

        self.grant_and_verify()

        snapshot = self.eligible()[0]

        snapshot["company_id"] += 99999

        self.assertFalse(self.revalidate(snapshot))

    def test_snapshot_wrong_channel(self):

        self.grant_and_verify()

        snapshot = self.eligible()[0]

        snapshot["channel"] = "WHATSAPP"

        self.assertFalse(self.revalidate(snapshot))

    def test_snapshot_wrong_recipient_key(self):

        self.grant_and_verify()

        snapshot = self.eligible()[0]

        snapshot["recipient_key"] = "UNKNOWN"

        self.assertFalse(self.revalidate(snapshot))

    def test_snapshot_wrong_address(self):

        self.grant_and_verify()

        snapshot = self.eligible()[0]

        snapshot["recipient_address"] = "wrong@example.com"

        self.assertFalse(self.revalidate(snapshot))

    def test_snapshot_wrong_consent_id(self):

        self.grant_and_verify()

        snapshot = self.eligible()[0]

        snapshot["consent_id"] += 99999

        self.assertFalse(self.revalidate(snapshot))
