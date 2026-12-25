"""Read-only internal newspaper and notice inspection APIs."""

from django.db.models import Count, Q
from django.shortcuts import get_object_or_404

from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from companies.internal_api import CompanyPagination
from companies.internal_permissions import has_internal_permission

from collection.models import CollectionRun

from documents.models import (
    SourceDocument,
    DocumentPage,
    ProcessingJob,
)

from notices.models import (
    Notice,
    NoticePage,
    NoticeEntity,
    NoticeExtractionEvidence,
    ReviewHistory,
)


NEWSPAPER_PERMISSIONS = (
    "documents.view_sourcedocument",
)

PAGE_PERMISSIONS = (
    "documents.view_sourcedocument",
    "documents.view_documentpage",
)

NOTICE_PERMISSIONS = (
    "documents.view_sourcedocument",
    "notices.view_notice",
)

DOCUMENT_FIELDS = (
    "id",
    "source_id",
    "title",
    "publication_date",
    "document_type",
    "status",
    "downloaded_at",
    "created_at",
    "updated_at",
)

PAGE_FIELDS = (
    "id",
    "document_id",
    "page_number",
    "page_type",
    "page_width",
    "page_height",
    "processing_status",
    "created_at",
    "updated_at",
)

NOTICE_FIELDS = (
    "id",
    "title",
    "notice_type",
    "confidence",
    "status",
    "reviewed_by_id",
    "reviewed_at",
    "created_at",
    "updated_at",
)


class InspectionPermission(BasePermission):

    message = "Internal inspection permission required."

    def has_permission(self, request, view):

        required = view.get_required_permissions()

        return bool(required) and all(
            has_internal_permission(
                request.user,
                permission,
            )
            for permission in required
        )


class InspectionThrottle(UserRateThrottle):

    scope = "internal_newspaper_inspection"
    rate = "180/min"


class InspectionEndpoint(APIView):

    authentication_classes = [SessionAuthentication]
    permission_classes = [InspectionPermission]
    throttle_classes = [InspectionThrottle]

    http_method_names = ["get", "head", "options"]

    required_permissions = ()

    def get_required_permissions(self):
        return self.required_permissions

    def paginate(self, request, queryset):

        paginator = CompanyPagination()

        page = paginator.paginate_queryset(
            queryset,
            request,
            view=self,
        )

        if page is None:
            return Response(list(queryset))

        return paginator.get_paginated_response(
            list(page)
        )

    def finalize_response(
        self, request, response, *args, **kwargs
    ):

        response = super().finalize_response(
            request, response, *args, **kwargs
        )

        response["Cache-Control"] = "private, no-store"

        return response

    def filter_choice(
        self, request, queryset, model, field
    ):

        value = request.query_params.get(field)

        if value is None:
            return queryset

        choices = model._meta.get_field(field).choices

        if choices:

            allowed = {
                key for key, label in choices
            }

            if value not in allowed:
                raise serializers.ValidationError({
                    field: "Invalid filter value."
                })

        elif len(value) > 100:

            raise serializers.ValidationError({
                field: "Invalid filter value."
            })

        return queryset.filter(**{field: value})


class InternalCollectionListView(InspectionEndpoint):

    required_permissions = (
        "collection.view_collectionrun",
    )

    def get(self, request):

        queryset = self.filter_choice(
            request,
            CollectionRun.objects.all(),
            CollectionRun,
            "status",
        )

        queryset = queryset.order_by(
            "-started_at", "-pk"
        ).values(
            "id",
            "request_type",
            "scheduled_local_date",
            "started_at",
            "finished_at",
            "status",
            "total_documents",
            "successful_documents",
            "failed_documents",
        )

        return self.paginate(request, queryset)


class InternalNewspaperListView(InspectionEndpoint):

    required_permissions = NEWSPAPER_PERMISSIONS

    def get(self, request):

        queryset = SourceDocument.objects.all()

        queryset = self.filter_choice(
            request,
            queryset,
            SourceDocument,
            "status",
        )

        query = request.query_params.get("search", "").strip()

        if len(query) > 150:
            raise serializers.ValidationError(
                {"search": "Search term is too long."}
            )

        if query:
            queryset = queryset.filter(
                title__icontains=query
            )

        date = request.query_params.get("publication_date")

        if date is not None:

            date = serializers.DateField().run_validation(
                date
            )

            queryset = queryset.filter(
                publication_date=date
            )

        queryset = queryset.order_by(
            "-publication_date", "-pk"
        ).values(*DOCUMENT_FIELDS)

        return self.paginate(request, queryset)


class InternalNewspaperDetailView(InspectionEndpoint):

    required_permissions = (
        *PAGE_PERMISSIONS,
        "notices.view_notice",
        "notices.view_noticepage",
    )

    def get(self, request, pk):

        document = get_object_or_404(
            SourceDocument.objects.values(
                *DOCUMENT_FIELDS
            ),
            pk=pk,
        )

        pages = DocumentPage.objects.filter(
            document_id=pk
        )

        document["page_count"] = pages.count()

        document["page_status_counts"] = list(
            pages.values("processing_status")
            .annotate(total=Count("pk"))
            .order_by("processing_status")
        )

        document["notice_count"] = (
            NoticePage.objects.filter(
                document_page__document_id=pk
            )
            .values("notice_id")
            .distinct()
            .count()
        )

        return Response(document)


class InternalNewspaperPagesView(InspectionEndpoint):

    required_permissions = PAGE_PERMISSIONS

    def get(self, request, pk):

        get_object_or_404(
            SourceDocument.objects.only("pk"),
            pk=pk,
        )

        queryset = DocumentPage.objects.filter(
            document_id=pk
        ).order_by(
            "page_number", "pk"
        ).values(*PAGE_FIELDS)

        return self.paginate(request, queryset)


class InternalNewspaperPageDetailView(InspectionEndpoint):

    required_permissions = PAGE_PERMISSIONS

    def get(self, request, pk, page_id):

        page = get_object_or_404(
            DocumentPage.objects.values(
                *PAGE_FIELDS,
                "extracted_text",
                "ocr_text",
            ),
            pk=page_id,
            document_id=pk,
        )

        return Response(page)


class InternalNewspaperJobsView(InspectionEndpoint):

    required_permissions = (
        *NEWSPAPER_PERMISSIONS,
        "documents.view_processingjob",
    )

    def get(self, request, pk):

        get_object_or_404(
            SourceDocument.objects.only("pk"),
            pk=pk,
        )

        queryset = ProcessingJob.objects.filter(
            document_id=pk
        ).order_by(
            "-created_at", "-pk"
        ).values(
            "id",
            "document_id",
            "page_id",
            "job_type",
            "status",
            "retry_count",
            "max_retries",
            "started_at",
            "completed_at",
            "created_at",
        )

        return self.paginate(request, queryset)


class InternalNoticeListView(InspectionEndpoint):

    required_permissions = (
        *NOTICE_PERMISSIONS,
        "notices.view_noticepage",
    )

    def get(self, request):

        queryset = Notice.objects.all()

        queryset = self.filter_choice(
            request,
            queryset,
            Notice,
            "status",
        )

        queryset = self.filter_choice(
            request,
            queryset,
            Notice,
            "confidence",
        )

        document_id = request.query_params.get("document_id")

        if document_id is not None:

            document_id = serializers.IntegerField(
                min_value=1,
                max_value=9223372036854775807,
            ).run_validation(document_id)

            get_object_or_404(
                SourceDocument.objects.only("pk"),
                pk=document_id,
            )

            notice_ids = NoticePage.objects.filter(
                document_page__document_id=document_id
            ).values("notice_id")

            queryset = queryset.filter(
                pk__in=notice_ids
            )

        query = request.query_params.get("search", "").strip()

        if len(query) > 150:
            raise serializers.ValidationError(
                {"search": "Search term is too long."}
            )

        if query:
            queryset = queryset.filter(
                Q(title__icontains=query)
                | Q(notice_type__icontains=query)
            )

        queryset = queryset.order_by(
            "-created_at", "-pk"
        ).values(*NOTICE_FIELDS)

        return self.paginate(request, queryset)


class InternalNoticeDetailView(InspectionEndpoint):

    required_permissions = NOTICE_PERMISSIONS

    def get(self, request, pk):

        notice = get_object_or_404(
            Notice.objects.values(
                *NOTICE_FIELDS,
                "notice_text",
                "summary",
            ),
            pk=pk,
        )

        return Response(notice)


class InternalNoticeRelatedView(InspectionEndpoint):

    resource = ""

    RESOURCE_PERMISSIONS = {
        "pages": (
            "notices.view_noticepage",
            "documents.view_documentpage",
        ),
        "entities": (
            "notices.view_noticeentity",
        ),
        "evidence": (
            "notices.view_noticepage",
            "notices.view_noticeextractionevidence",
        ),
        "history": (
            "notices.view_reviewhistory",
        ),
    }

    def get_required_permissions(self):

        extra = self.RESOURCE_PERMISSIONS.get(
            self.resource
        )

        if not extra:
            return ()

        return (*NOTICE_PERMISSIONS, *extra)

    def get(self, request, pk):

        get_object_or_404(
            Notice.objects.only("pk"),
            pk=pk,
        )

        if self.resource == "pages":

            queryset = NoticePage.objects.filter(
                notice_id=pk
            ).order_by(
                "page_sequence", "pk"
            ).values(
                "id",
                "notice_id",
                "document_page_id",
                "document_page__document_id",
                "document_page__page_number",
                "page_sequence",
                "bounding_box",
                "coordinate_format",
                "coordinate_unit",
                "extracted_text",
                "created_at",
            )

        elif self.resource == "entities":

            queryset = NoticeEntity.objects.filter(
                notice_id=pk
            ).order_by("pk").values(
                "id",
                "entity_type",
                "value",
                "confidence",
                "source_text",
                "created_at",
                "updated_at",
            )

        elif self.resource == "evidence":

            queryset = NoticeExtractionEvidence.objects.filter(
                notice_page__notice_id=pk
            ).order_by("-created_at", "-pk").values(
                "id",
                "notice_page_id",
                "schema_version",
                "pipeline_version",
                "language",
                "decision",
                "notice_category",
                "payload_hash",
                "created_at",
            )

        elif self.resource == "history":

            queryset = ReviewHistory.objects.filter(
                notice_id=pk
            ).order_by("-created_at", "-pk").values(
                "id",
                "reviewed_by_id",
                "action",
                "previous_status",
                "new_status",
                "comments",
                "created_at",
            )

        else:

            raise serializers.ValidationError(
                "Unsupported resource."
            )

        return self.paginate(request, queryset)
