from datetime import date
from unittest.mock import patch

from django.test import TestCase

from monitoring.models import (
    MonitoringSchedule,
    MonitoringRun,
)

from monitoring.services.eligibility import (
    get_eligible_properties,
    initialize_property_results,
    is_property_still_eligible,
)


class MonitoringEligibilityTests(TestCase):

    def setUp(self):

        self.schedule = MonitoringSchedule.objects.create(
            name="Eligibility Test Schedule",
        )

        self.run = MonitoringRun.objects.create(
            schedule=self.schedule,
            monitoring_date=date(2026, 12, 23),
        )

    @patch(
        "monitoring.services.eligibility."
        "get_monitorable_properties"
    )
    def test_reuses_central_eligibility_service(
        self,
        service,
    ):

        result = get_eligible_properties()

        service.assert_called_once_with()

        self.assertIs(
            result,
            service.return_value,
        )

    @patch(
        "monitoring.services.eligibility."
        "get_eligible_properties",
        return_value=[],
    )
    def test_no_eligible_properties(
        self,
        service,
    ):

        initialize_property_results(
            self.run.id
        )

        self.run.refresh_from_db()

        self.assertEqual(
            self.run.total_properties,
            0,
        )

        self.assertEqual(
            self.run.results.count(),
            0,
        )

    def test_completed_run_rejected(self):

        self.run.status = (
            MonitoringRun.Status.COMPLETED
        )

        self.run.save()

        with self.assertRaises(ValueError):

            initialize_property_results(
                self.run.id
            )

    def test_failed_run_rejected(self):

        self.run.status = (
            MonitoringRun.Status.FAILED
        )

        self.run.save()

        with self.assertRaises(ValueError):

            initialize_property_results(
                self.run.id
            )

    @patch(
        "monitoring.services.eligibility."
        "get_eligible_properties"
    )
    def test_property_eligibility_rechecked(
        self,
        service,
    ):

        service.return_value.filter.return_value.exists.return_value = True

        self.assertTrue(
            is_property_still_eligible(1)
        )

        service.return_value.filter.assert_called_once_with(
            pk=1,
        )

    @patch(
        "monitoring.services.eligibility."
        "get_eligible_properties"
    )
    def test_ineligible_property_rejected(
        self,
        service,
    ):

        service.return_value.filter.return_value.exists.return_value = False

        self.assertFalse(
            is_property_still_eligible(1)
        )
