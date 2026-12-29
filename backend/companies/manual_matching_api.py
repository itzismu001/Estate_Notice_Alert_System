"""Bounded, manager-initiated matching of existing approved notices."""
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404

from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from companies.matching_api import InternalMatchView, REVIEW, read_permissions
from companies.models import Company
from companies.services.internal_roles import ROLE_MANAGER, ROLE_OWNER, get_internal_role
from matching.models import PropertyMatch
from monitoring.services.eligibility import is_property_still_eligible
from monitoring.services.matching_persistence import persist_monitoring_candidate
from notices.models import Notice
from properties.models import Property

MAX_NOTICES = 100


def id_field(**kwargs):
    return serializers.IntegerField(min_value=1, max_value=9223372036854775807, **kwargs)


class CatalogFilters(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["companies", "properties", "notices"])
    company_id = id_field(required=False)
    search = serializers.CharField(required=False, allow_blank=True, max_length=200)


class RunRequest(serializers.Serializer):
    company_id = id_field()
    property_id = id_field()
    scope = serializers.ChoiceField(choices=["selected", "all", "date"])
    notice_id = id_field(required=False)
    publication_date = serializers.DateField(required=False)

    def validate(self, attrs):
        scope = attrs["scope"]
        if (scope == "selected") != ("notice_id" in attrs):
            raise serializers.ValidationError("Select exactly one notice for selected scope.")
        if (scope == "date") != ("publication_date" in attrs):
            raise serializers.ValidationError("Publication date is required only for date scope.")
        return attrs


class ManualMatchingView(InternalMatchView):
    internal_permission_map = {**read_permissions(REVIEW), "POST": REVIEW}

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if get_internal_role(request.user) not in {ROLE_OWNER, ROLE_MANAGER}:
            raise PermissionDenied("Only managers and owners can run matching.")

    def get(self, request):
        filters = CatalogFilters(data=request.query_params)
        filters.is_valid(raise_exception=True)
        values = filters.validated_data
        kind = values["kind"]
        search = values.get("search", "")

        if kind == "companies":
            rows = Company.objects.filter(status="ACTIVE").order_by("name", "pk")
            if search:
                rows = rows.filter(Q(name__icontains=search) | Q(company_code__icontains=search))
            return self.paginate(request, rows, lambda page: [
                {"id": row.pk, "label": f"{row.name} ({row.company_code})"}
                for row in page
            ])
        if kind == "properties":
            if "company_id" not in values:
                raise ValidationError("Select a company first.")
            rows = Property.objects.filter(
                company_id=values["company_id"], company__status="ACTIVE",
                monitoring_status=Property.MonitoringStatus.ACTIVE,
                identifiers__isnull=False,
            ).distinct().order_by("property_code", "pk")
            if search:
                rows = rows.filter(
                    Q(property_code__icontains=search) | Q(project_name__icontains=search)
                )
            return self.paginate(request, rows, lambda page: [
                {"id": row.pk, "label": f"{row.property_code} — {row.project_name}"}
                for row in page
            ])
        rows = Notice.objects.filter(status=Notice.Status.APPROVED).order_by("-pk")
        if search:
            criteria = Q(title__icontains=search)
            if search.isascii() and search.isdigit() and len(search) <= 18:
                criteria |= Q(pk=int(search))
            rows = rows.filter(criteria)
        return self.paginate(request, rows, lambda page: [
            {"id": row.pk, "label": f"#{row.pk} — {row.title or 'Untitled notice'}"}
            for row in page
        ])

    @transaction.atomic
    def post(self, request):
        serializer = RunRequest(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        prop = get_object_or_404(Property.objects.select_for_update(), pk=values["property_id"])
        company = get_object_or_404(Company.objects.select_for_update(), pk=prop.company_id)
        if company.pk != values["company_id"]:
            raise ValidationError("Property does not belong to the selected company.")
        if not is_property_still_eligible(prop.pk):
            raise ValidationError("Property or company is not eligible for monitoring.")

        notices = Notice.objects.filter(status=Notice.Status.APPROVED)
        if values["scope"] == "selected":
            notices = notices.filter(pk=values["notice_id"])
        elif values["scope"] == "date":
            notices = notices.filter(
                notice_pages__document_page__document__publication_date=values["publication_date"]
            ).distinct()

        notice_ids = list(notices.order_by("pk").values_list("pk", flat=True)[:MAX_NOTICES + 1])
        if not notice_ids:
            raise ValidationError("No approved notices found for this selection.")
        if len(notice_ids) > MAX_NOTICES:
            raise ValidationError(
                f"More than {MAX_NOTICES} approved notices. Select a date or a specific notice."
            )

        results = []
        for notice_id in notice_ids:
            notice = Notice.objects.select_for_update().filter(pk=notice_id).first()
            if notice is None:
                results.append({"notice_id": notice_id, "status": "BLOCKED",
                                "reason": "Notice no longer exists", "match_id": None})
                continue
            outcome = persist_monitoring_candidate(property=prop, notice=notice)
            match_id = outcome.get("match_id")
            match = PropertyMatch.objects.filter(
                pk=match_id, property=prop, notice=notice
            ).first() if match_id else None
            results.append({
                "notice_id": notice_id,
                "status": outcome["status"],
                "reason": outcome["reason"],
                "match_id": match.pk if match else None,
                "match_level": match.match_level if match else None,
                "score": match.match_score if match else None,
            })
        return Response({
            "property_id": prop.pk,
            "evaluated": len(results),
            "created": sum(row["status"] == "CREATED" for row in results),
            "results": results,
            "automatic_alert_allowed": False,
        })
