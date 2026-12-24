"""Determine whether a property match can be persisted."""

PERSISTABLE_DECISIONS = frozenset({
    "STRONG",
    "POTENTIAL",
    "CONFLICT",
})


def persistence_result(status, reason, schedule=None):

    return {
        "status": status,
        "reason": reason,
        "schedule": schedule,
        "can_persist": status == "READY",
        "requires_review": status in {
            "READY",
            "MANUAL_REVIEW",
        },
        "automatic_alert_allowed": False,
    }


def evaluate_persistence_eligibility(
    *,
    registered_property,
    notice,
    evaluation,
):

    if registered_property.monitoring_status != "ACTIVE":
        return persistence_result(
            "BLOCKED",
            "Property monitoring is inactive",
        )

    if notice.status != "APPROVED":
        return persistence_result(
            "BLOCKED",
            "Notice is not approved",
        )

    if not registered_property.pk or not notice.pk:
        return persistence_result(
            "BLOCKED",
            "Unsaved property or notice",
        )

    if (
        evaluation.get("property_id") != registered_property.pk
        or evaluation.get("notice_id") != notice.pk
    ):
        return persistence_result(
            "BLOCKED",
            "Evaluation identity mismatch",
        )

    if evaluation.get("status") != "EVALUATED":
        return persistence_result(
            "MANUAL_REVIEW",
            "Property schedule association required",
        )

    schedules = evaluation.get("schedules", [])

    if not schedules:
        return persistence_result(
            "MANUAL_REVIEW",
            "No evaluated schedules",
        )

    if evaluation.get("schedule_count") != len(schedules):
        return persistence_result(
            "BLOCKED",
            "Inconsistent schedule count",
        )

    candidates = []

    for schedule in schedules:

        comparison = schedule.get("comparison", {})
        scoring = schedule.get("scoring", {})

        decision = comparison.get("decision")
        score = scoring.get("match_score")

        if (
            type(score) is not int
            or not 0 <= score <= 100
        ):
            return persistence_result(
                "BLOCKED",
                "Invalid match score",
            )

        if scoring.get("decision") != decision:
            return persistence_result(
                "BLOCKED",
                "Inconsistent scoring decision",
            )

        if schedule.get("unmapped_entities"):
            return persistence_result(
                "MANUAL_REVIEW",
                "Unmapped schedule evidence",
            )

        if decision == "AMBIGUOUS":
            return persistence_result(
                "MANUAL_REVIEW",
                "Ambiguous property information",
            )

        if decision in PERSISTABLE_DECISIONS:

            if not comparison.get("matched_identifiers"):
                return persistence_result(
                    "BLOCKED",
                    "Missing identifier evidence",
                )

            candidates.append(schedule)

        elif decision not in {"NO_MATCH", "INSUFFICIENT"}:
            return persistence_result(
                "BLOCKED",
                "Unsupported matching decision",
            )

    if not candidates:
        return persistence_result(
            "SKIPPED",
            "No eligible property match",
        )

    if len(candidates) > 1:
        return persistence_result(
            "MANUAL_REVIEW",
            "Multiple relevant property schedules",
        )

    return persistence_result(
        "READY",
        "Eligible for pending administrator review",
        candidates[0],
    )
