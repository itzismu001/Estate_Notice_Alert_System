from django.contrib.admin.views.decorators import (
    staff_member_required,
)

from django.shortcuts import render, get_object_or_404
from django.utils import timezone

from sources.models import Source
from documents.models import SourceDocument
from notices.models import NoticePage


@staff_member_required
def newspaper_workspace(request):

    documents = (
        SourceDocument.objects.select_related("source")
        .order_by("-created_at")
    )

    selected_document = None
    notice_pages = []

    document_id = request.GET.get("document")

    if document_id:

        selected_document = get_object_or_404(
            documents,
            pk=document_id,
        )

        notice_pages = list(
            NoticePage.objects.filter(
                document_page__document=selected_document
            )
            .select_related(
                "notice",
                "document_page",
            )
            .prefetch_related("notice__entities")
            .order_by(
                "document_page__page_number",
                "id",
            )
        )

    context = {
        "sources": Source.objects.filter(
            is_active=True,
            source_type=Source.SourceType.NEWSPAPER,
        ),
        "documents": documents[:30],
        "selected_document": selected_document,
        "notice_pages": notice_pages,
        "total_documents": documents.count(),
        "total_notices": len(notice_pages),
        "total_crops": sum(
            bool(page.crop_image_path)
            for page in notice_pages
        ),
        "today": timezone.localdate(),
    }

    return render(
        request,
        "documents/workspace.html",
        context,
    )
