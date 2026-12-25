from hashlib import sha256

from django.core.exceptions import (
    PermissionDenied,
    ValidationError as ModelError,
)
from django.db import IntegrityError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404

from rest_framework import serializers
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.throttling import UserRateThrottle

from companies.company_draft_api import DraftEndpoint, StrictInput
from companies.internal_auth import private_response
from companies.internal_permissions import (
    IsInternalManager,
    has_internal_permission,
)

from properties.models import (
    PropertyRegistrationDraft,
    PropertyRegistrationHistory,
)

from property_files.models import (
    PropertyDocument,
    PropertyDraftDocument,
)

from properties.services.property_drafts import (
    visible_property_drafts,
    create_property_draft,
    edit_property_draft,
    submit_property_draft,
    review_property_draft,
    upload_property_draft_document,
    remove_property_draft_document,
)


class PropertyDraftThrottle(UserRateThrottle):
    scope = "property_drafts"
    rate = "120/min"


class CreateInput(StrictInput):
    company_id = serializers.IntegerField(min_value=1)
    payload = serializers.DictField()


class RevisionInput(StrictInput):
    expected_revision = serializers.IntegerField(min_value=1)


class EditInput(RevisionInput):
    payload = serializers.DictField()


class ReviewInput(RevisionInput):
    decision = serializers.ChoiceField(
        choices=["APPROVED", "RETURNED", "REJECTED"]
    )
    reason = serializers.CharField(max_length=5000)


class UploadInput(RevisionInput):
    upload = serializers.FileField(max_length=255)

    category = serializers.ChoiceField(
        choices=PropertyDocument.Kind.choices
    )

    reference = serializers.CharField(
        max_length=150,
        required=False,
        allow_blank=True,
        default="",
    )

    document_date = serializers.DateField(
        required=False,
        allow_null=True,
        default=None,
    )


class RemoveInput(RevisionInput):
    reason = serializers.CharField(max_length=5000)


class PropertyDraftSerializer(serializers.ModelSerializer):

    company_name = serializers.CharField(
        source="company.name",
        read_only=True,
    )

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
        model = PropertyRegistrationDraft

        fields = [
            "id",
            "company",
            "company_name",
            "payload",
            "status",
            "revision",
            "created_by",
            "created_by_username",
            "reviewed_by",
            "reviewed_by_username",
            "reviewed_at",
            "review_reason",
            "approved_property",
            "created_at",
            "updated_at",
        ]

        read_only_fields = fields


class DraftDocumentSerializer(serializers.ModelSerializer):

    uploaded_by_username = serializers.CharField(
        source="uploaded_by.username",
        read_only=True,
    )

    class Meta:
        model = PropertyDraftDocument

        fields = [
            "id",
            "category",
            "reference",
            "document_date",
            "original_name",
            "extension",
            "size_bytes",
            "sha256",
            "uploaded_by",
            "uploaded_by_username",
            "uploaded_at",
        ]

        read_only_fields = fields


class PropertyHistorySerializer(serializers.ModelSerializer):

    actor_username = serializers.CharField(
        source="actor.username",
        read_only=True,
    )

    class Meta:
        model = PropertyRegistrationHistory

        fields = [
            "id",
            "actor",
            "actor_username",
            "action",
            "previous_status",
            "new_status",
            "revision",
            "payload_snapshot",
            "document_snapshot",
            "reason",
            "created_at",
        ]

        read_only_fields = fields


class PropertyDraftEndpoint(DraftEndpoint):

    parser_classes = [JSONParser]
    throttle_classes = [PropertyDraftThrottle]

    def get_draft(self, request, pk):
        return get_object_or_404(
            visible_property_drafts(request.user),
            pk=pk,
        )

    def validate_input(self, request, serializer_class):
        serializer = serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    def draft_response(self, draft, status=200):
        return private_response(
            PropertyDraftSerializer(draft).data,
            status,
        )

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(
            request, response, *args, **kwargs
        )

        response["Cache-Control"] = "private, no-store"

        return response

    def handle_exception(self, exc):

        if isinstance(exc, ModelError):
            exc = serializers.ValidationError(
                exc.message_dict
                if hasattr(exc, "message_dict")
                else {"detail": exc.messages}
            )

        elif isinstance(exc, IntegrityError):
            exc = serializers.ValidationError({
                "detail": "Record conflicts with existing data."
            })

        return super().handle_exception(exc)


class PropertyDraftListView(PropertyDraftEndpoint):

    def get(self, request):

        queryset = visible_property_drafts(request.user)

        status = request.query_params.get("status")

        if status:
            if status not in PropertyRegistrationDraft.Status.values:
                raise serializers.ValidationError("Invalid status.")

            queryset = queryset.filter(status=status)

        if request.query_params.get("mine") == "1":
            queryset = queryset.filter(created_by=request.user)

        return self.paginate(
            request,
            queryset.order_by("-updated_at", "-pk"),
            PropertyDraftSerializer,
        )

    def post(self, request):

        values = self.validate_input(request, CreateInput)

        draft = create_property_draft(
            actor=request.user,
            **values,
        )

        return self.draft_response(draft, 201)


class PropertyDraftDetailView(PropertyDraftEndpoint):

    def get(self, request, pk):
        return self.draft_response(
            self.get_draft(request, pk)
        )

    def patch(self, request, pk):

        self.get_draft(request, pk)

        values = self.validate_input(request, EditInput)

        draft = edit_property_draft(
            actor=request.user,
            draft_id=pk,
            **values,
        )

        return self.draft_response(draft)


class PropertyDraftSubmitView(PropertyDraftEndpoint):

    def post(self, request, pk):

        self.get_draft(request, pk)

        values = self.validate_input(request, RevisionInput)

        draft = submit_property_draft(
            actor=request.user,
            draft_id=pk,
            **values,
        )

        return self.draft_response(draft)


class PropertyDraftReviewView(PropertyDraftEndpoint):

    permission_classes = [IsInternalManager]

    def post(self, request, pk):

        self.get_draft(request, pk)

        values = self.validate_input(request, ReviewInput)

        required = [
            "properties.add_property",
            "properties.add_propertyidentifier",
        ]

        if values["decision"] == "APPROVED":
            required.append(
                "property_files.add_propertydocument"
            )

        if not all(
            has_internal_permission(request.user, permission)
            for permission in required
        ):
            raise PermissionDenied("Review permission required.")

        draft = review_property_draft(
            actor=request.user,
            draft_id=pk,
            **values,
        )

        return self.draft_response(draft)


class PropertyDraftDocumentsView(PropertyDraftEndpoint):

    parser_classes = [MultiPartParser]

    def get(self, request, pk):

        draft = self.get_draft(request, pk)

        documents = draft.supporting_documents.filter(
            removed_at__isnull=True,
        ).select_related("uploaded_by").order_by("-uploaded_at", "-pk")

        return self.paginate(
            request,
            documents,
            DraftDocumentSerializer,
        )

    def post(self, request, pk):

        self.get_draft(request, pk)

        values = self.validate_input(request, UploadInput)

        document = upload_property_draft_document(
            actor=request.user,
            draft_id=pk,
            **values,
        )

        draft = self.get_draft(request, pk)

        return private_response({
            "document": DraftDocumentSerializer(document).data,
            "draft": PropertyDraftSerializer(draft).data,
        }, 201)


class PropertyDraftDocumentRemoveView(PropertyDraftEndpoint):

    def post(self, request, pk, doc_id):

        self.get_draft(request, pk)

        values = self.validate_input(request, RemoveInput)

        remove_property_draft_document(
            actor=request.user,
            draft_id=pk,
            document_id=doc_id,
            **values,
        )

        return self.draft_response(
            self.get_draft(request, pk)
        )


class PropertyDraftDocumentDownloadView(PropertyDraftEndpoint):

    def get(self, request, pk, doc_id):

        draft = self.get_draft(request, pk)

        required = [
            "property_files.view_propertydocument",
            "property_files.download_propertydocument",
        ]

        if not all(
            has_internal_permission(request.user, permission)
            for permission in required
        ):
            raise PermissionDenied("Download permission required.")

        document = get_object_or_404(
            draft.supporting_documents.filter(
                removed_at__isnull=True
            ),
            pk=doc_id,
        )

        content = bytes(document.content)

        if (
            len(content) != document.size_bytes
            or sha256(content).hexdigest() != document.sha256
            or document.extension not in {
                ".pdf", ".png", ".jpg", ".jpeg"
            }
        ):
            raise serializers.ValidationError(
                "Document integrity verification failed."
            )

        response = HttpResponse(
            content,
            content_type="application/octet-stream",
        )

        response["Content-Disposition"] = (
            f'attachment; filename="property-document-{doc_id}'
            f'{document.extension}"'
        )

        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"

        return response


class PropertyDraftHistoryView(PropertyDraftEndpoint):

    def get(self, request, pk):

        draft = self.get_draft(request, pk)

        return self.paginate(
            request,
            draft.history.select_related("actor").order_by("-revision"),
            PropertyHistorySerializer,
        )
