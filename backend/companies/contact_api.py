"""Internal company contact and notification consent APIs."""

from collections.abc import Mapping

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction

from rest_framework import (
    filters,
    mixins,
    serializers,
    status,
    viewsets,
)
from rest_framework.authentication import SessionAuthentication
from rest_framework.decorators import action
from rest_framework.exceptions import (
    APIException,
    NotFound,
    PermissionDenied,
)
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from companies.internal_permissions import has_internal_permission
from companies.services.internal_roles import get_internal_role

from companies.internal_api import (
    CompanyPagination,
    InternalCompanyPermission,
)

from companies.models import (
    Company,
    CompanyContact,
    CompanyContactConsent,
    CompanyContactConsentHistory,
)

from companies.services.contact_consent import (
    ConsentConflict,
    change_contact_consent,
    update_company_contact,
)


class ContactAPIConflict(APIException):

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Contact or consent conflict."
    default_code = "contact_conflict"


def active_staff(user):

    return get_internal_role(user) is not None


class InternalContactPermission(InternalCompanyPermission):

    def has_permission(self, request, view):

        user = request.user

        if not active_staff(user):
            return False

        if not all(
            has_internal_permission(user, permission)
            for permission in [
                "companies.view_company",
                "companies.view_companycontact",
            ]
        ):
            return False

        return super().has_permission(request, view)


class InternalConsentPermission(BasePermission):

    def has_permission(self, request, view):

        user = request.user

        if not active_staff(user):
            return False

        permissions = [
            "companies.view_company",
            "companies.view_companycontact",
            "companies.view_companycontactconsent",
        ]

        if view.action == "consent_actions":

            permissions.append(
                "companies.change_companycontactconsent"
            )

        if view.action == "consent_history":

            permissions.append(
                "companies.view_companycontactconsenthistory"
            )

        return all(
            has_internal_permission(user, permission)
            for permission in permissions
        )


class StrictInputMixin:

    def to_internal_value(self, data):

        if isinstance(data, Mapping):

            writable = {
                name
                for name, field in self.fields.items()
                if not field.read_only
            }

            invalid = set(data) - writable

            if invalid:

                raise serializers.ValidationError({
                    name: "Unknown or read-only field."
                    for name in sorted(invalid)
                })

        return super().to_internal_value(data)


def call_service(function, *args, **kwargs):

    try:

        return function(*args, **kwargs)

    except DjangoValidationError as exc:

        raise serializers.ValidationError(
            getattr(exc, "message_dict", exc.messages)
        ) from exc

    except ConsentConflict as exc:

        raise ContactAPIConflict(str(exc)) from exc

    except PermissionError as exc:

        raise PermissionDenied(str(exc)) from exc

    except (
        Company.DoesNotExist,
        CompanyContact.DoesNotExist,
    ) as exc:

        raise NotFound(
            "Company or contact was not found."
        ) from exc

    except IntegrityError as exc:

        raise ContactAPIConflict(
            "Contact information conflicts with an existing record."
        ) from exc


class CompanyContactSerializer(
    StrictInputMixin,
    serializers.ModelSerializer,
):

    email = serializers.EmailField(
        max_length=254,
        required=False,
        allow_blank=True,
    )

    phone_number = serializers.CharField(
        max_length=16,
        required=False,
        allow_blank=True,
    )

    notes = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=5000,
    )

    class Meta:

        model = CompanyContact
        validators = []

        fields = [
            "id",
            "company",
            "name",
            "designation",
            "email",
            "phone_number",
            "is_active",
            "notes",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "created_by",
            "updated_by",
            "created_at",
            "updated_at",
        ]

    def validate_company(self, value):

        if (
            self.instance is not None
            and value.pk != self.instance.company_id
        ):

            raise serializers.ValidationError(
                "A contact cannot be transferred to another company."
            )

        return value

    def create(self, validated_data):

        actor = self.context["request"].user

        @transaction.atomic
        def create_contact():

            company = Company.objects.select_for_update().get(
                pk=validated_data["company"].pk,
            )

            return CompanyContact.objects.create(
                **{
                    **validated_data,
                    "company": company,
                },
                created_by=actor,
                updated_by=actor,
            )

        return call_service(create_contact)

    def update(self, instance, validated_data):

        validated_data.pop("company", None)

        return call_service(
            update_company_contact,
            contact_id=instance.pk,
            actor=self.context["request"].user,
            changes=validated_data,
        )


class ConsentReadSerializer(serializers.ModelSerializer):

    class Meta:

        model = CompanyContactConsent

        fields = [
            "id",
            "contact",
            "channel",
            "destination",
            "status",
            "consent_text",
            "consented_at",
            "verified_at",
            "verification_reference",
            "withdrawn_at",
            "revision",
            "updated_by",
            "created_at",
            "updated_at",
        ]

        read_only_fields = fields


class ConsentActionSerializer(
    StrictInputMixin,
    serializers.Serializer,
):

    channel = serializers.ChoiceField(
        choices=CompanyContactConsent.Channel.choices,
    )

    action = serializers.ChoiceField(
        choices=[
            "GRANTED",
            "VERIFIED",
            "WITHDRAWN",
            "VERIFICATION_REVOKED",
        ],
    )

    expected_revision = serializers.IntegerField(
        min_value=0,
        max_value=2147483647,
    )

    expected_destination = serializers.CharField(
        max_length=254,
    )

    reason = serializers.CharField(
        max_length=2000,
    )

    consent_text = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=5000,
    )

    verification_reference = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=500,
    )


class ConsentHistorySerializer(serializers.ModelSerializer):

    channel = serializers.CharField(
        source="consent.channel",
        read_only=True,
    )

    class Meta:

        model = CompanyContactConsentHistory

        fields = [
            "id",
            "consent",
            "channel",
            "action",
            "revision",
            "previous_status",
            "new_status",
            "destination",
            "consent_text",
            "verification_reference",
            "consented_at",
            "verified_at",
            "withdrawn_at",
            "reason",
            "actor",
            "created_at",
        ]

        read_only_fields = fields


class InternalContactViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):

    authentication_classes = [SessionAuthentication]

    permission_classes = [InternalContactPermission]

    serializer_class = CompanyContactSerializer

    pagination_class = CompanyPagination

    http_method_names = [
        "get", "post", "patch", "head", "options"
    ]

    filter_backends = [filters.SearchFilter]

    search_fields = [
        "name",
        "designation",
        "email",
        "phone_number",
        "company__name",
    ]

    def finalize_response(self, request, response, *args, **kwargs):

        response = super().finalize_response(
            request, response, *args, **kwargs
        )

        response["Cache-Control"] = "no-store"

        return response

    def get_queryset(self):

        queryset = CompanyContact.objects.select_related(
            "company",
        ).order_by("name", "pk")

        company_id = self.request.query_params.get(
            "company_id"
        )

        if company_id is not None:

            company_id = serializers.IntegerField(
                min_value=1,
                max_value=9223372036854775807,
            ).run_validation(company_id)

            queryset = queryset.filter(
                company_id=company_id,
            )

        return queryset

    @action(
        detail=True,
        methods=["get"],
        url_path="consents",
        permission_classes=[InternalConsentPermission],
    )
    def consents(self, request, pk=None):

        contact = self.get_object()

        records = contact.consents.order_by("channel")

        serializer = ConsentReadSerializer(
            records,
            many=True,
        )

        return Response(serializer.data)

    @action(
        detail=True,
        methods=["post"],
        url_path="consent-actions",
        permission_classes=[InternalConsentPermission],
    )
    def consent_actions(self, request, pk=None):

        contact = self.get_object()

        serializer = ConsentActionSerializer(
            data=request.data,
        )

        serializer.is_valid(raise_exception=True)

        consent = call_service(
            change_contact_consent,
            contact_id=contact.pk,
            actor=request.user,
            **serializer.validated_data,
        )

        return Response(
            ConsentReadSerializer(consent).data,
            status=status.HTTP_200_OK,
        )

    @action(
        detail=True,
        methods=["get"],
        url_path="consent-history",
        permission_classes=[InternalConsentPermission],
    )
    def consent_history(self, request, pk=None):

        contact = self.get_object()

        records = (
            CompanyContactConsentHistory.objects
            .filter(consent__contact=contact)
            .select_related("consent", "actor")
            .order_by("-created_at", "-pk")
        )

        channel = request.query_params.get("channel")

        if channel is not None:

            if channel not in CompanyContactConsent.Channel.values:

                raise serializers.ValidationError({
                    "channel": "Unsupported channel."
                })

            records = records.filter(
                consent__channel=channel,
            )

        page = self.paginate_queryset(records)

        if page is not None:

            return self.get_paginated_response(
                ConsentHistorySerializer(
                    page,
                    many=True,
                ).data
            )

        return Response(
            ConsentHistorySerializer(
                records,
                many=True,
            ).data
        )
