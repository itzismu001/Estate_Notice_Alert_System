from monitoring.services.timeout import expire_monitoring_run
from monitoring.models import MonitoringRun

from monitoring.services.orchestration import prepare_monitoring_run
from monitoring.services.execution import execute_monitoring_run
from monitoring.services.coverage import calculate_run_coverage


def run_monitoring_pipeline(run_id):
    run = MonitoringRun.objects.get(pk=run_id)

    if run.status not in ("PENDING", "RUNNING"):
        return {
            "run_id": run_id,
            "status": run.status,
            "automatic_alert_allowed": False,
        }

    preparation = prepare_monitoring_run(run_id)

    run.refresh_from_db()

    coverage = calculate_run_coverage(run)

    if coverage != "COMPLETE":
        timeout_result = expire_monitoring_run(run_id)

        if timeout_result.get("expired"):
            return timeout_result

        if timeout_result["status"] == "READY":
            return {
                "status": "READY_FOR_RETRY",
                "run_id": run_id,
                "automatic_alert_allowed": False,
            }

        return {
            "run_id": run_id,
            "status": "WAITING_FOR_DOCUMENTS",
            "coverage": coverage,
            "preparation": preparation,
            "automatic_alert_allowed": False,
        }

    execution = execute_monitoring_run(run_id)

    run.refresh_from_db()

    return {
        "run_id": run_id,
        "status": run.status,
        "coverage": coverage,
        "preparation": preparation,
        "execution": execution,
        "automatic_alert_allowed": False,
    }
