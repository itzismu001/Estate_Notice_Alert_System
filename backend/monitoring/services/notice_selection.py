from django.db.models import Subquery

from documents.models import DocumentPage
from notices.models import Notice

from monitoring.models import MonitoringRunDocument


def get_monitorable_notices(run):
    """
    Return non-rejected notices linked to successfully
    processed pages of monitored newspapers.
    """

    document_ids = run.documents.filter(
        status__in=[
            MonitoringRunDocument.Status.COMPLETED,
            MonitoringRunDocument.Status.PARTIAL,
        ],
        document__isnull=False,
    ).values("document_id")

    return (
        Notice.objects.filter(
            notice_pages__document_page__document_id__in=(
                Subquery(document_ids)
            ),
            notice_pages__document_page__processing_status=(
                DocumentPage.ProcessingStatus.COMPLETED
            ),
            status__in=[
                Notice.Status.NEEDS_REVIEW,
                Notice.Status.APPROVED,
            ],
        )
        .prefetch_related(
            "entities",
            "notice_pages",
        )
        .distinct()
        .order_by("id")
    )
