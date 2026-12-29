"""Read-only newspaper configuration. No provider requests or task dispatch."""
from django.conf import settings
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.views import APIView

from collection.models import ScheduledCollectionSource
from companies.internal_permissions import IsInternalMember, has_internal_permission
from companies.services.internal_roles import ROLE_OWNER, get_internal_role
from sources.models import Source


class CatalogPages(PageNumberPagination):
    page_size = 20


class InternalSourceCatalog(APIView):
    authentication_classes = [SessionAuthentication]
    permission_classes = [IsInternalMember]
    http_method_names = ["get", "head", "options"]

    def finalize_response(self, request, response, *args, **kwargs):
        result = super().finalize_response(request, response, *args, **kwargs)
        result["Cache-Control"] = "private, no-store"
        return result

    def get(self, request):
        if not has_internal_permission(request.user, "sources.view_source"):
            raise PermissionDenied()
        sources = Source.objects.filter(
            source_type=Source.SourceType.NEWSPAPER
        ).order_by("name", "pk").values(
            "id", "name", "region", "language", "is_active"
        )
        pages = CatalogPages()
        return pages.get_paginated_response(pages.paginate_queryset(sources, request))


class InternalCollectionSchedules(InternalSourceCatalog):
    def get(self, request):
        user = request.user
        if (get_internal_role(user) != ROLE_OWNER
                or not has_internal_permission(user, "sources.view_source")
                or not has_internal_permission(user, "collection.view_scheduledcollectionsource")):
            raise PermissionDenied()
        items = ScheduledCollectionSource.objects.filter(
            source__source_type=Source.SourceType.NEWSPAPER
        ).order_by("source__name", "pk").values(
            "id", "source__name", "source__is_active", "provider",
            "collection_time", "timezone", "is_enabled"
        )
        pages = CatalogPages()
        response = pages.get_paginated_response(pages.paginate_queryset(items, request))
        response.data["beat_configured"] = any(
            entry.get("task") == "collection.run_configured_scheduled_collections"
            for entry in getattr(settings, "CELERY_BEAT_SCHEDULE", {}).values()
            if isinstance(entry, dict)
        )
        return response
