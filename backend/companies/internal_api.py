"""Staff-operated company registration and contact management."""

import re

from django.db import IntegrityError, transaction
from rest_framework import filters, mixins, serializers, viewsets
from rest_framework.authentication import SessionAuthentication
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import DjangoModelPermissions
from rest_framework.validators import UniqueValidator

from companies.models import Company
from companies.services.internal_roles import get_internal_role
from companies.internal_permissions import has_internal_permission


class InternalCompanyPermission(DjangoModelPermissions):

    perms_map = {
        **DjangoModelPermissions.perms_map,
        "GET": ["%(app_label)s.view_%(model_name)s"],
        "HEAD": ["%(app_label)s.view_%(model_name)s"],
        "OPTIONS": ["%(app_label)s.view_%(model_name)s"],
    }

    def has_permission(self, request, view):

        user = request.user

        if get_internal_role(user) is None:
            return False

        if request.method not in self.perms_map:
            return False

        queryset = view.get_queryset()

        required = self.get_required_permissions(
            request.method,
            queryset.model,
        )

        return bool(required) and all(
            has_internal_permission(user, permission)
            for permission in required
        )


class CompanyCodeField(serializers.CharField):

    def to_internal_value(self, data):

        value = super().to_internal_value(data)

        return value.strip().upper()


class InternalCompanySerializer(serializers.ModelSerializer):

    company_code = CompanyCodeField(
        max_length=50,
        validators=[
            UniqueValidator(
                queryset=Company.objects.all(),
                lookup="iexact",
            ),
        ],
    )

    class Meta:

        model = Company

        fields = [
            "id",
            "company_code",
            "name",
            "registration_number",
            "contact_person",
            "email",
            "phone",
            "address",
            "city",
            "state",
            "postal_code",
            "status",
            "notes",
            "created_by",
            "created_at",
            "updated_at",
        ]

        read_only_fields = [
            "id",
            "created_by",
            "created_at",
            "updated_at",
        ]

    def validate_phone(self, value):

        value = value.strip()

        digits = re.sub(r"[^0-9]", "", value)

        if (
            not re.fullmatch(r"\+?[0-9(). -]+", value)
            or not 7 <= len(digits) <= 15
        ):
            raise serializers.ValidationError(
                "Enter a valid contact number format."
            )

        return value


class CompanyPagination(PageNumberPagination):

    page_size = 25
    page_size_query_param = "page_size"
    max_page_size = 100


class InternalCompanyViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):

    authentication_classes = [SessionAuthentication]

    permission_classes = [InternalCompanyPermission]

    serializer_class = InternalCompanySerializer

    pagination_class = CompanyPagination

    http_method_names = [
        "get", "post", "patch", "head", "options"
    ]

    filter_backends = [filters.SearchFilter]

    search_fields = [
        "company_code",
        "name",
        "contact_person",
        "city",
    ]

    def get_queryset(self):

        queryset = Company.objects.order_by("name", "pk")

        if self.request.method == "PATCH":
            return queryset.select_for_update()

        return queryset

    def _save_company(self, serializer, **kwargs):

        try:
            with transaction.atomic():
                serializer.save(**kwargs)

        except IntegrityError:

            code = serializer.validated_data.get("company_code")

            if code:
                queryset = Company.objects.filter(
                    company_code__iexact=code
                )

                if serializer.instance:
                    queryset = queryset.exclude(
                        pk=serializer.instance.pk
                    )

                if queryset.exists():
                    raise serializers.ValidationError({
                        "company_code": "Company code already exists."
                    })

            raise

    def perform_create(self, serializer):

        self._save_company(
            serializer,
            created_by=self.request.user,
        )

    def perform_update(self, serializer):

        self._save_company(serializer)

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):

        return super().partial_update(
            request,
            *args,
            **kwargs,
        )
