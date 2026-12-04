from django.db.models import Prefetch
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from notices.evidence_serializers import NoticeExtractionEvidenceSerializer
from notices.models import NoticeEntity, NoticeExtractionEvidence
from notices.serializers import NoticeEntitySerializer
from notices.services.property_match_verification import (
    PropertyMatchVerificationConflict,
    reject_property_match,
    revoke_property_match_verification,
    verify_property_match,
)
from searches.models import PropertyMatchVerificationHistory, SavedSearchMatch


class VerificationRemarksSerializer(serializers.Serializer):
    remarks = serializers.CharField(
        max_length=5000,
        allow_blank=False,
        trim_whitespace=True,
    )


class PropertyMatchVerificationSerializer(serializers.ModelSerializer):
    customer_id = serializers.IntegerField(source="saved_search.user_id", read_only=True)
    customer_username = serializers.CharField(source="saved_search.user.username", read_only=True)
    notice_title = serializers.CharField(source="notice.title", read_only=True)
    notice_status = serializers.CharField(source="notice.status", read_only=True)
    decided_by_username = serializers.CharField(
        source="verification_decided_by.username",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = SavedSearchMatch
        fields = [
            "id",
            "saved_search",
            "customer_id",
            "customer_username",
            "notice",
            "notice_title",
            "notice_status",
            "matched_at",
            "is_current",
            "matched_criteria",
            "verification_status",
            "verification_decided_by",
            "decided_by_username",
            "verification_decided_at",
            "verification_remarks",
            "verification_evidence",
        ]
        read_only_fields = fields


class PropertyMatchVerificationHistorySerializer(serializers.ModelSerializer):
    administrator_username = serializers.CharField(
        source="administrator.username",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = PropertyMatchVerificationHistory
        fields = [
            "id",
            "match_id_snapshot",
            "saved_search_id_snapshot",
            "notice_id_snapshot",
            "action",
            "administrator",
            "administrator_username",
            "remarks",
            "evidence",
            "previous_evidence",
            "created_at",
        ]
        read_only_fields = fields


class VerificationPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = "page_size"
    max_page_size = 100


class PropertyMatchVerificationViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = PropertyMatchVerificationSerializer
    permission_classes = [IsAdminUser]
    pagination_class = VerificationPagination

    def get_queryset(self):
        queryset = SavedSearchMatch.objects.select_related(
            "saved_search",
            "saved_search__user",
            "notice",
            "verification_decided_by",
        ).prefetch_related(
            Prefetch("saved_search__criteria"),
        ).order_by("matched_at", "id")
        if self.action == "list":
            return queryset.filter(
                is_current=True,
                verification_status=SavedSearchMatch.VerificationStatus.PENDING,
                notice__status="APPROVED",
                saved_search__is_active=True,
                saved_search__user__is_active=True,
            )
        return queryset

    def _apply_decision(self, request, *, operation):
        serializer = VerificationRemarksSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        operation_args = {
            "match_id": self.get_object().pk,
            "administrator": request.user,
            "remarks": serializer.validated_data["remarks"],
        }
        try:
            match, changed = operation(**operation_args)
        except PropertyMatchVerificationConflict as error:
            return Response({"detail": str(error)}, status=status.HTTP_409_CONFLICT)
        except ValueError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response({
            "changed": changed,
            "match": PropertyMatchVerificationSerializer(match).data,
        })

    @action(detail=True, methods=["get"])
    def evidence(self, request, pk=None):
        match = self.get_object()
        entities = NoticeEntity.objects.filter(
            notice=match.notice,
        ).order_by("entity_type", "id")
        extraction = NoticeExtractionEvidence.objects.filter(
            notice_page__notice=match.notice,
        ).select_related("notice_page__document_page").order_by(
            "notice_page__page_sequence",
            "id",
        )
        return Response({
            "match": PropertyMatchVerificationSerializer(match).data,
            "matched_criteria": match.matched_criteria,
            "extracted_entities": NoticeEntitySerializer(entities, many=True).data,
            "extraction_evidence": NoticeExtractionEvidenceSerializer(extraction, many=True).data,
            "scope_note": (
                "This is an internal assessment of notice-to-property identity. "
                "It is not certification of ownership, legal title, or absence of disputes."
            ),
        })

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        match = self.get_object()
        history = match.verification_history.select_related(
            "administrator",
        ).order_by("created_at", "id")
        return Response(PropertyMatchVerificationHistorySerializer(history, many=True).data)

    @action(detail=True, methods=["post"])
    def verify(self, request, pk=None):
        return self._apply_decision(request, operation=verify_property_match)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._apply_decision(request, operation=reject_property_match)

    @action(detail=True, methods=["post"])
    def revoke(self, request, pk=None):
        return self._apply_decision(
            request,
            operation=revoke_property_match_verification,
        )
