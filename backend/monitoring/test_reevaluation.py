from django.test import TestCase, override_settings

from matching import test_verified_associations as fixtures
from monitoring import test_monitoring_coverage as coverage

from matching.models import PropertyMatch

from monitoring.models import (
    MonitoringResult,
    MonitoringReevaluation,
    CompanyAlert,
)

from monitoring.services.coverage import (
    initialize_expected_sources,
    refresh_run_document_coverage,
)

from monitoring.services.reevaluation import (
    discover_reevaluations,
    execute_reevaluation,
    execute_pending_reevaluations,
)

from monitoring.services.reevaluation_automation import (
    execute_periodic_reevaluation,
)

from monitoring.tasks import (
    execute_periodic_reevaluation_task,
)


class MonitoringReevaluationTests(TestCase):

    submit = fixtures.VerifiedAssociationTests.submit
    create_document = coverage.MonitoringCoverageTests.create_document

    def setUp(self):

        fixtures.VerifiedAssociationTests.setUp(self)
        coverage.MonitoringCoverageTests.setUp(self)

        initialize_expected_sources(self.run.pk)

        document = self.create_document(
            page_count=1,
            page_statuses=["COMPLETED"],
        )

        self.notice.notice_pages.all().delete()

        self.notice.notice_pages.create(
            document_page=document.pages.get(),
            extracted_text=self.notice.notice_text,
        )

        refresh_run_document_coverage(self.run.pk)

        self.run.refresh_from_db()

        self.run.status = "PARTIAL"
        self.run.properties_initialized = True
        self.run.total_properties = 1
        self.run.save()

        self.result = MonitoringResult.objects.create(
            monitoring_run=self.run,
            property=self.prop,
            status="INCOMPLETE",
        )

    def discover(self):
        return discover_reevaluations(
            run_id=self.run.pk,
            limit=10,
        )

    def test_unverified_notice_not_queued(self):

        self.assertEqual(
            self.discover()["created"], 0
        )

        self.assertFalse(
            MonitoringReevaluation.objects.exists()
        )

    def test_discovery_prevents_duplicates(self):

        self.submit()

        self.assertEqual(
            self.discover()["created"], 1
        )

        self.assertEqual(
            self.discover()["created"], 0
        )

        self.assertEqual(
            MonitoringReevaluation.objects.count(), 1
        )

    def test_verified_notice_creates_pending_match(self):

        self.submit()

        original = MonitoringResult.objects.filter(
            pk=self.result.pk
        ).values().get()

        self.discover()

        job = MonitoringReevaluation.objects.get()

        result = execute_reevaluation(job.pk)

        self.assertEqual(
            result["status"], "COMPLETED"
        )

        job.refresh_from_db()

        self.assertIsNotNone(job.match_id)

        self.assertEqual(
            job.match.review_status,
            "PENDING_REVIEW",
        )

        self.assertEqual(
            MonitoringResult.objects.filter(
                pk=self.result.pk
            ).values().get(),
            original,
        )

        execute_reevaluation(job.pk)

        self.assertEqual(
            PropertyMatch.objects.count(), 1
        )

        self.assertFalse(
            CompanyAlert.objects.exists()
        )

    def test_paused_property_blocks_execution(self):

        self.submit()
        self.discover()

        self.prop.monitoring_status = "PAUSED"
        self.prop.save()

        job = MonitoringReevaluation.objects.get()

        result = execute_reevaluation(job.pk)

        self.assertEqual(
            result["status"], "BLOCKED"
        )

        self.assertFalse(
            PropertyMatch.objects.exists()
        )

    def test_changed_evidence_blocks_execution(self):

        self.submit()
        self.discover()

        self.notice.entities.update(
            source_text="Changed evidence"
        )

        job = MonitoringReevaluation.objects.get()

        result = execute_reevaluation(job.pk)

        self.assertEqual(
            result["status"], "BLOCKED"
        )

        self.assertFalse(
            PropertyMatch.objects.exists()
        )

    def test_periodic_automation(self):

        self.submit()

        result = execute_periodic_reevaluation(
            limit=10
        )

        self.assertEqual(
            result["status"], "COMPLETED"
        )

        self.assertEqual(result["created"], 1)

        self.assertEqual(
            PropertyMatch.objects.count(), 1
        )

        repeated = execute_periodic_reevaluation(
            limit=10
        )

        self.assertEqual(repeated["created"], 0)

        self.assertFalse(
            CompanyAlert.objects.exists()
        )

    @override_settings(
        MONITORING_REEVALUATION_ENABLED=False
    )
    def test_disabled_task(self):

        self.assertEqual(
            execute_periodic_reevaluation_task.run()["status"],
            "DISABLED",
        )

    def test_failed_job_recovery(self):

        from datetime import timedelta
        from django.utils import timezone
        from monitoring.services.reevaluation_recovery import (
            recover_reevaluations,
        )

        self.submit()
        self.discover()

        job = MonitoringReevaluation.objects.get()

        MonitoringReevaluation.objects.filter(
            pk=job.pk
        ).update(
            status="FAILED",
            attempt_count=1,
            updated_at=timezone.now() - timedelta(minutes=10),
        )

        preview = recover_reevaluations()

        self.assertEqual(preview["selected"], 1)
        self.assertEqual(preview["recovered"], 0)

        job.refresh_from_db()
        self.assertEqual(job.status, "FAILED")

        result = recover_reevaluations(apply=True)

        self.assertEqual(result["recovered"], 1)

        job.refresh_from_db()

        self.assertEqual(job.status, "PENDING")
        self.assertEqual(job.attempt_count, 1)

        execute_reevaluation(job.pk)

        job.refresh_from_db()

        self.assertEqual(job.status, "COMPLETED")
        self.assertEqual(job.attempt_count, 2)

        self.assertFalse(CompanyAlert.objects.exists())

    def test_recovery_limit_enforced(self):

        from datetime import timedelta
        from django.utils import timezone
        from monitoring.services.reevaluation_recovery import (
            recover_reevaluations,
        )

        self.submit()
        self.discover()

        MonitoringReevaluation.objects.update(
            status="FAILED",
            attempt_count=3,
            updated_at=timezone.now() - timedelta(minutes=10),
        )

        result = recover_reevaluations(apply=True)

        self.assertEqual(result["recovered"], 0)

        self.assertEqual(
            MonitoringReevaluation.objects.get().status,
            "FAILED",
        )
