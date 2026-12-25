from collections.abc import Mapping

from django.shortcuts import get_object_or_404

from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.views import APIView

from companies.internal_api import CompanyPagination
from companies.internal_auth import private_response
from companies.internal_permissions import IsInternalMember

from companies.models import (
    CompanyRegistrationDraft,
    CompanyRegistrationHistory,
)

from companies.services.company_drafts import (
    visible_drafts,
    create_company_draft,
    edit_company_draft,
    submit_company_draft,
    review_company_draft,
)


class StrictInput(serializers.Serializer):

    def to_internal_value(self, data):

        if isinstance(data, Mapping):

            unknown = set(data) - set(self.fields)

            if unknown:
                raise serializers.ValidationError({
                    key: "Unexpected field."
                    for key in sorted(unknown)
                })

        return super().to_internal_value(data)


class CreateDraftSerializer(StrictInput):
    payload = serializers.DictField()


class EditDraftSerializer(StrictInput):
    payload = serializers.DictField()
    expected_revision = serializers.IntegerField(min_value=1)


class DraftActionSerializer(StrictInput):

    action = serializers.ChoiceField(
        choices=[
            "SUBMITTED",
            "APPROVED",
            "RETURNED",
            "REJECTED",
        ]
    )

    expected_revision = serializers.IntegerField(min_value=1)

    reason = serializers.CharField(
        max_length=2000,
        required=False,
        allow_blank=True,
        default="",
    )


class CompanyDraftSerializer(serializers.ModelSerializer):

    created_by_username = serializers.CharField(
        source="created_by.username",
        read_only=True,
    )

    reviewed_by_username = serializers.CharField(
        source="reviewed_by.username",
        read_only=True,
        allow_null=True,
    )

    class Meta:
        model = CompanyRegistrationDraft

        fields = [
            "id",
            "payload",
            "status",
            "revision",
            "created_by",
            "created_by_username",
            "reviewed_by",
            "reviewed_by_username",
            "reviewed_at",
            "review_reason",
            "approved_company",
            "created_at",
            "updated_at",
        ]

        read_only_fields = fields


class DraftHistorySerializer(serializers.ModelSerializer):

    actor_username = serializers.CharField(
        source="actor.username",
        read_only=True,
    )

    class Meta:
        model = CompanyRegistrationHistory

        fields = [
            "id",
            "actor_username",
            "action",
            "previous_status",
            "new_status",
            "revision",
            "reason",
            "payload_snapshot",
            "created_at",
        ]

        read_only_fields = fields


class DraftEndpoint(APIView):

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsInternalMember]

    def paginate(self, request, queryset, serializer_class):

        paginator = CompanyPagination()

        page = paginator.paginate_queryset(
            queryset, request, view=self
        )

        response = paginator.get_paginated_response(
            serializer_class(page, many=True).data
        )

        response["Cache-Control"] = "no-store"

        return response


class CompanyDraftListView(DraftEndpoint):

    def get(self, request):

        queryset = visible_drafts(request.user)

        status = request.query_params.get("status")

        if status:

            if status not in CompanyRegistrationDraft.Status.values:
                raise serializers.ValidationError("Invalid status.")

            queryset = queryset.filter(status=status)

        if request.query_params.get("mine") == "1":
            queryset = queryset.filter(created_by=request.user)

        return self.paginate(
            request, queryset, CompanyDraftSerializer
        )

    def post(self, request):

        serializer = CreateDraftSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        draft = create_company_draft(
            actor=request.user,
            **serializer.validated_data,
        )

        return private_response(
            CompanyDraftSerializer(draft).data,
            201,
        )


class CompanyDraftDetailView(DraftEndpoint):

    def get(self, request, pk):

        draft = get_object_or_404(
            visible_drafts(request.user),
            pk=pk,
        )

        return private_response(
            CompanyDraftSerializer(draft).data
        )

    def patch(self, request, pk):

        serializer = EditDraftSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        draft = edit_company_draft(
            actor=request.user,
            draft_id=pk,
            **serializer.validated_data,
        )

        return private_response(
            CompanyDraftSerializer(draft).data
        )


class CompanyDraftActionView(DraftEndpoint):

    def post(self, request, pk):

        serializer = DraftActionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        values = serializer.validated_data

        if values["action"] == "SUBMITTED":

            draft = submit_company_draft(
                actor=request.user,
                draft_id=pk,
                expected_revision=values["expected_revision"],
            )

        else:

            draft = review_company_draft(
                actor=request.user,
                draft_id=pk,
                **values,
            )

        return private_response(
            CompanyDraftSerializer(draft).data
        )


class CompanyDraftHistoryView(DraftEndpoint):

    def get(self, request, pk):

        draft = get_object_or_404(
            visible_drafts(request.user),
            pk=pk,
        )

        return self.paginate(
            request,
            draft.history.select_related("actor"),
            DraftHistorySerializer,
        )
