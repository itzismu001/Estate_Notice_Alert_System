from django.core.exceptions import ValidationError as ModelError
from django.db import IntegrityError, transaction
from django.http import Http404
from rest_framework import generics, permissions, serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.exceptions import PermissionDenied
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from companies.models import Company
from companies.internal_permissions import (
    has_internal_permission,
    IsInternalManager,
)
from companies.services.internal_roles import get_internal_role, ROLE_OWNER
from notices.customer_permissions import IsActiveCustomer
from notices.api_throttles import CustomerDetailThrottle, CustomerSearchThrottle
from .models import Property
from .portfolio_serializers import CompanySerializer, PortfolioSerializer, StaffPropertySerializer
from .services.access import get_accessible_properties
from .services.monitoring import activate_property_monitoring, pause_property_monitoring


class Pages(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100


class StaffLimit(UserRateThrottle):
    scope = "portfolio_staff"
    rate = "120/min"


class StaffAccess(permissions.BasePermission):
    def has_permission(self, request, view):
        user = request.user

        if get_internal_role(user) is None:
            return False

        needed = list(view.read_permissions)

        if request.method not in permissions.SAFE_METHODS:
            needed.extend(view.write_permissions)

        return bool(needed) and all(
            has_internal_permission(user, permission)
            for permission in needed
        )


class StaffEndpoint:
    authentication_classes = [SessionAuthentication]
    permission_classes = [StaffAccess]
    throttle_classes = [StaffLimit]
    pagination_class = Pages
    read_permissions = ("properties.view_property", "companies.view_company",
                        "properties.view_propertyidentifier")
    write_permissions = ("properties.change_property",)

    def handle_exception(self, exc):
        if isinstance(exc, ModelError):
            exc = serializers.ValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else {"detail": exc.messages}
            )
        elif isinstance(exc, IntegrityError):
            exc = serializers.ValidationError({"detail": "Record conflicts with existing data."})
        return super().handle_exception(exc)

    @transaction.atomic
    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class Companies(StaffEndpoint, generics.ListCreateAPIView):
    read_permissions = ("companies.view_company",)
    write_permissions = ("companies.add_company",)
    queryset = Company.objects.order_by("name", "pk")
    serializer_class = CompanySerializer


class Properties(StaffEndpoint, generics.ListCreateAPIView):

    def post(self, request, *args, **kwargs):

        if get_internal_role(request.user) != ROLE_OWNER:
            raise PermissionDenied(
                "Use the property registration approval workflow."
            )

        return super().post(request, *args, **kwargs)

    write_permissions = ("properties.add_property", "properties.add_propertyidentifier")
    queryset = Property.objects.select_related("company").prefetch_related(
        "identifiers"
    ).order_by("-created_at", "-pk")
    serializer_class = StaffPropertySerializer


class PropertyDetail(StaffEndpoint, generics.RetrieveUpdateAPIView):
    http_method_names = ["get", "head", "options", "patch"]
    serializer_class = StaffPropertySerializer

    def get_queryset(self):
        if self.request.method == "PATCH":
            return Property.objects.select_for_update()
        return Properties.queryset.all()

    @transaction.atomic
    def patch(self, request, *args, **kwargs):
        record = self.get_object()
        if record.monitoring_status not in ("DRAFT", "PAUSED"):
            raise serializers.ValidationError({"detail": "Edit only draft or paused properties."})
        serializer = self.get_serializer(record, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class Monitoring(StaffEndpoint, APIView):
    permission_classes = [StaffAccess, IsInternalManager]

    def post(self, request, pk, action):
        change = {"activate": activate_property_monitoring, "pause": pause_property_monitoring}
        try:
            record = change[action](pk)
        except Property.DoesNotExist:
            raise Http404
        return Response({"id": record.pk, "monitoring_status": record.monitoring_status})


class CustomerEndpoint:
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsActiveCustomer]
    serializer_class = PortfolioSerializer
    pagination_class = Pages

    def get_queryset(self):
        return get_accessible_properties(self.request.user).filter(
            monitoring_status__in=["ACTIVE", "PAUSED"]
        ).order_by("-created_at", "-pk")


class CustomerProperties(CustomerEndpoint, generics.ListAPIView):
    throttle_classes = [CustomerSearchThrottle]


class CustomerProperty(CustomerEndpoint, generics.RetrieveAPIView):
    throttle_classes = [CustomerDetailThrottle]
