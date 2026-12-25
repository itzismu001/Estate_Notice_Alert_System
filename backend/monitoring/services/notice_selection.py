from django.db.models import Exists, OuterRef, Q, Subquery

from documents.models import DocumentPage
from notices.models import Notice, NoticePage
from monitoring.models import MonitoringRunDocument


def get_monitorable_notices(run):
    """
    Select notices only when every linked page belongs
    to a monitored document and has completed processing.
    """

    document_ids = run.documents.filter(
        status__in=[
            MonitoringRunDocument.Status.COMPLETED,
            MonitoringRunDocument.Status.PARTIAL,
        ],
        document__isnull=False,
    ).values("document_id")

    linked_pages = NoticePage.objects.filter(
        notice_id=OuterRef("pk"),
    )

    invalid_pages = linked_pages.filter(
        ~Q(
            document_page__document_id__in=Subquery(document_ids)
        )
        | ~Q(
            document_page__processing_status=(
                DocumentPage.ProcessingStatus.COMPLETED
            )
        )
    )

    return (
        Notice.objects.filter(
            status__in=[
                Notice.Status.NEEDS_REVIEW,
                Notice.Status.APPROVED,
            ],
        )
        .filter(
            Exists(linked_pages),
            ~Exists(invalid_pages),
        )
        .prefetch_related(
            "entities",
            "notice_pages",
        )
        .order_by("id")
    )
