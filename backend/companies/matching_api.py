from django.core.exceptions import (
    ObjectDoesNotExist,
    ValidationError as DjangoValidationError,
)
from django.db.models import Q
from django.shortcuts import get_object_or_404

from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from companies.internal_permissions import InternalActionPermission

from matching.models import PropertyMatch
from monitoring.models import PropertyMatchReviewHistory
from monitoring.services.match_review import review_property_match


READ = (
    "matching.view_propertymatch",
    "properties.view_property",
    "companies.view_company",
    "notices.view_notice",
)

EVIDENCE = READ + (
    "matching.view_propertymatchevidence",
)

HISTORY = READ + (
    "monitoring.view_propertymatchreviewhistory",
)

REVIEW = EVIDENCE + HISTORY + (
    "monitoring.review_propertymatch",
)


def read_permissions(required):
    return {
        "GET": required,
        "HEAD": required,
        "OPTIONS": required,
    }


class MatchPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class InternalMatchView(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalActionPermission]

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(
            request, response, *args, **kwargs
        )
        response["Cache-Control"] = "private, no-store"
        return response

    def paginate(self, request, queryset, transform=list):
        paginator = MatchPagination()

        page = paginator.paginate_queryset(
            queryset, request, view=self
        )

        return paginator.get_paginated_response(
            transform(page)
        )


def match_queryset():
    return PropertyMatch.objects.select_related(
        "property",
        "property__company",
        "notice",
    ).order_by("-created_at", "-pk")


def match_data(match):
    return {
        "id": match.pk,
        "property_id": match.property_id,
        "property_code": match.property.property_code,
        "project_name": match.property.project_name,
        "company_id": match.property.company_id,
        "company_name": match.property.company.name,
        "monitoring_status": match.property.monitoring_status,
        "notice_id": match.notice_id,
        "notice_title": match.notice.title,
        "notice_type": match.notice.notice_type,
        "notice_status": match.notice.status,
        "notice_confidence": match.notice.confidence,
        "match_level": match.match_level,
        "match_score": match.match_score,
        "review_status": match.review_status,
        "algorithm_version": match.algorithm_version,
        "created_at": match.created_at.isoformat(),
        "updated_at": match.updated_at.isoformat(),
    }


class MatchFilters(serializers.Serializer):
    review_status = serializers.ChoiceField(
        choices=PropertyMatch.ReviewStatus.choices,
        required=False,
    )

    match_level = serializers.ChoiceField(
        choices=PropertyMatch.MatchLevel.choices,
        required=False,
    )

    company_id = serializers.IntegerField(
        min_value=1,
        max_value=9223372036854775807,
        required=False,
    )

    property_id = serializers.IntegerField(
        min_value=1,
        max_value=9223372036854775807,
        required=False,
    )

    notice_id = serializers.IntegerField(
        min_value=1,
        max_value=9223372036854775807,
        required=False,
    )

    search = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=200,
    )


class PropertyMatchListView(InternalMatchView):
    internal_permission_map = read_permissions(READ)

    def get(self, request):

        filters = MatchFilters(data=request.query_params)
        filters.is_valid(raise_exception=True)

        values = dict(filters.validated_data)
        search = values.pop("search", "")

        company_id = values.pop("company_id", None)

        queryset = match_queryset().filter(**values)

        if company_id is not None:
            queryset = queryset.filter(
                property__company_id=company_id
            )

        if search:
            queryset = queryset.filter(
                Q(property__property_code__icontains=search)
                | Q(property__project_name__icontains=search)
                | Q(property__company__name__icontains=search)
                | Q(notice__title__icontains=search)
            )

        return self.paginate(
            request,
            queryset,
            lambda rows: [match_data(row) for row in rows],
        )


class PropertyMatchDetailView(InternalMatchView):
    internal_permission_map = read_permissions(READ)

    def get(self, request, pk):

        match = get_object_or_404(
            match_queryset(),
            pk=pk,
        )

        data = match_data(match)

        data.update({
            "match_summary": match.match_summary,
            "matched_fields": match.matched_fields,
            "conflicting_fields": match.conflicting_fields,
            "missing_fields": match.missing_fields,
            "property": {
                "current_owner": match.property.current_owner,
                "state": match.property.state,
                "district": match.property.district,
                "taluk": match.property.taluk,
                "village": match.property.village,
                "locality": match.property.locality,
            },
            "notice": {
                "title": match.notice.title,
                "summary": match.notice.summary,
                "notice_text": match.notice.notice_text,
            },
        })

        return Response(data)


class PropertyMatchEvidenceView(InternalMatchView):
    internal_permission_map = read_permissions(EVIDENCE)

    def get(self, request, pk):

        match = get_object_or_404(PropertyMatch, pk=pk)

        queryset = match.evidence.order_by("pk").values(
            "id",
            "field_name",
            "registered_value",
            "extracted_value",
            "normalized_registered_value",
            "normalized_extracted_value",
            "comparison_status",
            "source_text",
            "explanation",
            "notice_entity_id",
            "property_identifier_id",
            "created_at",
        )

        return self.paginate(request, queryset)


class PropertyMatchHistoryView(InternalMatchView):
    internal_permission_map = read_permissions(HISTORY)

    def get(self, request, pk):

        match = get_object_or_404(PropertyMatch, pk=pk)

        queryset = PropertyMatchReviewHistory.objects.filter(
            match=match
        ).order_by("-pk").values(
            "id",
            "administrator_id",
            "administrator__username",
            "previous_status",
            "new_status",
            "remarks",
            "evidence_snapshot",
        )

        return self.paginate(request, queryset)


class MatchReviewSerializer(serializers.Serializer):

    decision = serializers.ChoiceField(
        choices=[
            "CONFIRMED",
            "REJECTED",
            "NEEDS_INFORMATION",
        ],
    )

    expected_status = serializers.ChoiceField(
        choices=[
            "PENDING_REVIEW",
            "NEEDS_INFORMATION",
        ],
    )

    remarks = serializers.CharField(
        max_length=2000,
        allow_blank=False,
        trim_whitespace=True,
    )


    confirm = serializers.BooleanField(
        required=False,
        default=False,
    )

    def validate(self, attrs):

        if (
            attrs["decision"] == "CONFIRMED"
            and not attrs["confirm"]
        ):
            raise serializers.ValidationError({
                "confirm": "Explicit confirmation is required."
            })

        return attrs


class PropertyMatchReviewView(InternalMatchView):

    internal_permission_map = {
        "POST": REVIEW,
        "OPTIONS": REVIEW,
    }

    def post(self, request, pk):

        serializer = MatchReviewSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        values = dict(serializer.validated_data)
        values.pop("confirm", None)

        if (
            values["decision"] == "CONFIRMED"
            and PropertyMatch.objects.filter(
                pk=pk,
                match_level=PropertyMatch.MatchLevel.CONFLICT,
            ).exists()
        ):
            return Response(
                {
                    "error": (
                        "Conflicting matches cannot be confirmed. "
                        "Resolve conflicting information first."
                    )
                },
                status=400,
            )

        try:
            result = review_property_match(
                match_id=pk,
                administrator=request.user,
                **values,
            )

        except DjangoValidationError as error:
            return Response(
                {"error": error.messages},
                status=400,
            )

        except ObjectDoesNotExist:
            return Response(
                {"error": "Match or related record not found."},
                status=404,
            )

        return Response(result)
