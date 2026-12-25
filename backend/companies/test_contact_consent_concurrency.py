from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless

from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.test import TransactionTestCase

from companies.models import (
    Company,
    CompanyContact,
    CompanyContactConsent,
)

from companies.services.contact_consent import (
    ConsentConflict,
    change_contact_consent,
    get_eligible_recipients,
    update_company_contact,
)


@skipUnless(
    connection.vendor == "postgresql",
    "PostgreSQL is required for row-lock testing.",
)
class ContactConsentConcurrencyTests(TransactionTestCase):

    def setUp(self):

        self.operator = get_user_model().objects.create_user(
            username="concurrent_operator",
            is_staff=True,
            is_superuser=True,
        )

        self.company = Company.objects.create(
            company_code="CONCURRENT001",
            name="Concurrent Test Company",
            contact_person="Test Manager",
            email="company@example.com",
            phone="+12025550101",
            address="Test Address",
            city="Bengaluru",
            postal_code="560001",
        )

        self.contact = CompanyContact.objects.create(
            company=self.company,
            name="Test Contact",
            email="contact@example.com",
            phone_number="+12025550102",
        )

    def arguments(
        self,
        action,
        channel="EMAIL",
        revision=0,
    ):

        return {
            "contact_id": self.contact.pk,
            "channel": channel,
            "action": action,
            "expected_revision": revision,
            "expected_destination": (
                self.contact.email
                if channel == "EMAIL"
                else self.contact.phone_number
            ),
            "reason": "Concurrency validation",
            "consent_text": "Test consent evidence",
            "verification_reference": "TEST-REFERENCE",
        }

    def execute_concurrently(self, first, second):

        barrier = Barrier(2, timeout=10)

        actor_id = self.operator.pk

        def worker(operation):

            close_old_connections()

            try:

                actor = get_user_model().objects.get(
                    pk=actor_id,
                )

                barrier.wait()

                operation(actor)

                return "SUCCESS"

            except ConsentConflict:

                return "CONFLICT"

            finally:

                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:

            futures = [
                pool.submit(worker, first),
                pool.submit(worker, second),
            ]

            return [
                future.result(timeout=30)
                for future in futures
            ]

    def test_simultaneous_grant_same_channel(self):

        args = self.arguments("GRANTED")

        results = self.execute_concurrently(
            lambda actor: change_contact_consent(
                actor=actor, **args
            ),
            lambda actor: change_contact_consent(
                actor=actor, **args
            ),
        )

        self.assertCountEqual(
            results,
            ["SUCCESS", "CONFLICT"],
        )

        self.assertEqual(
            CompanyContactConsent.objects.count(),
            1,
        )

        consent = CompanyContactConsent.objects.get()

        self.assertEqual(consent.history.count(), 2)

    def test_simultaneous_independent_channels(self):

        email_args = self.arguments("GRANTED", "EMAIL")

        whatsapp_args = self.arguments(
            "GRANTED",
            "WHATSAPP",
        )

        results = self.execute_concurrently(
            lambda actor: change_contact_consent(
                actor=actor, **email_args
            ),
            lambda actor: change_contact_consent(
                actor=actor, **whatsapp_args
            ),
        )

        self.assertEqual(results, ["SUCCESS", "SUCCESS"])

        self.assertEqual(
            CompanyContactConsent.objects.count(),
            2,
        )

    def test_simultaneous_verification_and_withdrawal(self):

        consent = change_contact_consent(
            actor=self.operator,
            **self.arguments("GRANTED"),
        )

        verify_args = self.arguments(
            "VERIFIED",
            revision=consent.revision,
        )

        withdraw_args = self.arguments(
            "WITHDRAWN",
            revision=consent.revision,
        )

        results = self.execute_concurrently(
            lambda actor: change_contact_consent(
                actor=actor, **verify_args
            ),
            lambda actor: change_contact_consent(
                actor=actor, **withdraw_args
            ),
        )

        self.assertCountEqual(
            results,
            ["SUCCESS", "CONFLICT"],
        )

        consent.refresh_from_db()

        self.assertEqual(consent.revision, 3)

        if consent.status != "WITHDRAWN":

            change_contact_consent(
                actor=self.operator,
                **self.arguments(
                    "WITHDRAWN",
                    revision=consent.revision,
                ),
            )

        self.assertEqual(
            get_eligible_recipients(self.company.pk),
            [],
        )

    def test_destination_update_during_verification(self):

        consent = change_contact_consent(
            actor=self.operator,
            **self.arguments("GRANTED"),
        )

        verify_args = self.arguments(
            "VERIFIED",
            revision=consent.revision,
        )

        results = self.execute_concurrently(
            lambda actor: change_contact_consent(
                actor=actor, **verify_args
            ),
            lambda actor: update_company_contact(
                contact_id=self.contact.pk,
                actor=actor,
                changes={"email": "new@example.com"},
            ),
        )

        self.assertIn("SUCCESS", results)

        consent.refresh_from_db()

        self.assertEqual(consent.status, "INVALIDATED")

        self.assertEqual(
            get_eligible_recipients(self.company.pk),
            [],
        )
