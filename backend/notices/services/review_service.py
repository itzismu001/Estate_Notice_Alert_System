from django.db import transaction
from django.utils import timezone

from notices.models import Notice, ReviewHistory


class NoticeReviewConflict(Exception):
    pass


@transaction.atomic
def review_notice(
    *,
    notice_id,
    reviewer,
    new_status,
    comments="",
):
    """
    Review a notice using a database row lock.

    Notice status and review history are saved
    within the same atomic transaction.
    """

    if not reviewer.is_authenticated or not reviewer.is_staff:
        raise PermissionError(
            "Administrator access is required."
        )

    actions = {
        Notice.Status.APPROVED:
            ReviewHistory.Action.APPROVED,

        Notice.Status.REJECTED:
            ReviewHistory.Action.REJECTED,
    }

    if new_status not in actions:
        raise ValueError("Invalid review status.")

    if not isinstance(comments, str):
        raise ValueError("Comments must be a string.")

    if len(comments) > 5000:
        raise ValueError("Comments are too long.")

    notice = Notice.objects.select_for_update().get(
        pk=notice_id
    )

    if notice.status != Notice.Status.NEEDS_REVIEW:
        raise NoticeReviewConflict(
            f"Notice has already been reviewed: "
            f"{notice.status}"
        )

    previous_status = notice.status

    notice.status = new_status
    notice.reviewed_by = reviewer
    notice.reviewed_at = timezone.now()

    notice.save(
        update_fields=[
            "status",
            "reviewed_by",
            "reviewed_at",
            "updated_at",
        ]
    )

    ReviewHistory.objects.create(
        notice=notice,
        reviewed_by=reviewer,
        action=actions[new_status],
        previous_status=previous_status,
        new_status=new_status,
        comments=comments.strip(),
    )

    return notice
