"""Manager-only on-demand collection of already enabled newspaper editions."""

import logging
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection
from django.utils import timezone
from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from collection.models import CollectionRun, ScheduledCollectionSource
from collection.services.collection_dispatch_requests import (
    create_collection_dispatch,
    publish_collection_dispatch,
)
from collection.services.collection_requests import create_scheduled_collection_request
from collection.services.newspaper_providers import (
    ProviderConfigurationError,
    resolve_newspaper_provider,
)
from collection.tasks import execute_scheduled_collection_task
from companies.internal_permissions import InternalActionPermission, IsInternalManager
from sources.models import Source


logger = logging.getLogger(__name__)

TARGET_EDITIONS = (
    "Times of India Bengaluru",
    "Kannada Prabha Bengaluru",
    "Vijayavani Bengaluru",
    "Vishwavani Bengaluru",
)

PERMISSIONS = (
    "collection.view_collectionrun",
    "collection.view_collectionrundocument",
    "documents.view_sourcedocument",
    "sources.view_source",
)


class CollectionSelectionSerializer(serializers.Serializer):
    schedule_id = serializers.IntegerField(min_value=1)
    publication_date = serializers.DateField()


class CollectionStartSerializer(serializers.Serializer):
    selections = CollectionSelectionSerializer(many=True, min_length=1, max_length=20)
    confirm = serializers.BooleanField()

    def validate(self, attrs):
        if not attrs["confirm"]:
            raise serializers.ValidationError("Confirm collection of the selected editions.")
        ids = [item["schedule_id"] for item in attrs["selections"]]
        if len(ids) != len(set(ids)):
            raise serializers.ValidationError("A newspaper may only be selected once.")
        return attrs


def current_date(schedule):
    return timezone.now().astimezone(ZoneInfo(schedule.timezone)).date()


def schedule_blocker(schedule):
    if not schedule.source.is_active:
        return "Source is inactive."
    if not schedule.is_enabled:
        return "Collection schedule is disabled."
    try:
        definition = resolve_newspaper_provider(schedule.source.name)
        if definition.provider != schedule.provider:
            return "Configured provider does not match the schedule."
        current_date(schedule)
    except (ProviderConfigurationError, ValueError, ZoneInfoNotFoundError, TypeError):
        return "No valid authorized provider or time zone configured."
    return ""


def run_data(run):
    if not run:
        return None
    dispatch = run.dispatches.order_by("-pk").first()
    return {
        "id": run.pk,
        "status": run.status,
        "dispatch_status": dispatch.status if dispatch else None,
        "successful_documents": run.successful_documents,
        "failed_documents": run.failed_documents,
        "documents": [
            {
                "id": link.document_id,
                "status": link.document.status,
                "title": link.document.title,
            }
            for link in run.run_documents.select_related("document").order_by("pk")
        ],
    }


def edition_data(schedule, source_name):
    if schedule is None:
        return {
            "name": source_name,
            "schedule_id": None,
            "provider": None,
            "publication_date": None,
            "can_collect": False,
            "reason": "No enabled collection schedule or approved feed configured.",
            "run": None,
        }
    blocker = schedule_blocker(schedule)
    try:
        today = current_date(schedule)
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        today = None
    run = None
    if today:
        run = CollectionRun.objects.filter(
            scheduled_source=schedule, scheduled_local_date=today,
        ).first()
    if run and not blocker:
        blocker = (
            "Today's collection already has a run. See its status below."
            if run.status != CollectionRun.Status.FAILED
            else "Today's run failed. Use the collection recovery workflow."
        )
    return {
        "name": source_name,
        "schedule_id": schedule.pk,
        "provider": schedule.provider,
        "publication_date": today.isoformat() if today else None,
        "can_collect": not bool(blocker),
        "reason": blocker,
        "run": run_data(run),
    }


class InternalCollectExtractView(APIView):
    """No user supplied URLs, no new schedules, no notification actions."""

    authentication_classes = [SessionAuthentication]
    permission_classes = [IsInternalManager, InternalActionPermission]
    internal_permission_map = {
        "GET": PERMISSIONS, "HEAD": PERMISSIONS,
        "OPTIONS": PERMISSIONS, "POST": PERMISSIONS,
    }

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response

    def get(self, request):
        # Include the four intended editions, even if not yet configured.
        # Other server-configured schedules (e.g. the legacy Delhi edition)
        # are listed separately by name rather than mislabelled as Karnataka.
        schedules = {
            row.source.name: row
            for row in ScheduledCollectionSource.objects.filter(
                source__source_type=Source.SourceType.NEWSPAPER,
            ).select_related("source").order_by("source__name")
        }
        names = list(TARGET_EDITIONS)
        names.extend(name for name in schedules if name not in TARGET_EDITIONS)
        return Response({
            "editions": [edition_data(schedules.get(name), name) for name in names],
            "current_date_only": True,
        })

    def post(self, request):
        serializer = CollectionStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if connection.in_atomic_block or not connection.get_autocommit():
            return Response(
                {"detail": "Collection requires an autocommit request context."},
                status=503,
            )

        # Validate every source before creating any request.
        selected = serializer.validated_data["selections"]
        schedules = {
            row.pk: row
            for row in ScheduledCollectionSource.objects.filter(
                pk__in=[item["schedule_id"] for item in selected],
                source__source_type=Source.SourceType.NEWSPAPER,
            ).select_related("source")
        }
        for item in selected:
            schedule = schedules.get(item["schedule_id"])
            if not schedule:
                raise ValidationError("Selected newspaper schedule is unavailable.")
            blocker = schedule_blocker(schedule)
            if blocker:
                raise ValidationError(blocker)
            if item["publication_date"] != current_date(schedule):
                raise ValidationError("Only today's edition is supported. Reload today's dates.")

        results = []
        for item in selected:
            schedule = schedules[item["schedule_id"]]
            edition = item["publication_date"]
            # Repeated or concurrent clicks reuse the DB's unique source/date
            # request. Never relaunch a completed, failed or running run here.
            existing = CollectionRun.objects.filter(
                scheduled_source=schedule, scheduled_local_date=edition,
            ).first()
            if existing:
                results.append({
                    "schedule_id": schedule.pk, "name": schedule.source.name,
                    "outcome": "EXISTING_RUN", "run": run_data(existing),
                })
                continue
            try:
                run = create_scheduled_collection_request(
                    source_id=schedule.source_id, publication_date=edition,
                    schedule_id=schedule.pk,
                )
            except (ValidationError, DjangoValidationError):
                results.append({
                    "schedule_id": schedule.pk, "name": schedule.source.name,
                    "outcome": "NOT_QUEUED", "run": None,
                })
                continue

            if run.status != CollectionRun.Status.PENDING:
                outcome = "EXISTING_RUN"
            else:
                dispatch, _ = create_collection_dispatch(run.pk)
                if dispatch is None:
                    outcome = "NOT_ELIGIBLE"
                else:
                    dispatch, submitted = publish_collection_dispatch(
                        dispatch.pk, execute_scheduled_collection_task,
                    )
                    outcome = "SUBMITTED" if submitted else dispatch.status
            run.refresh_from_db()
            logger.info(
                "On-demand newspaper collection user=%s schedule=%s run=%s outcome=%s",
                request.user.pk, schedule.pk, run.pk, outcome,
            )
            results.append({
                "schedule_id": schedule.pk, "name": schedule.source.name,
                "outcome": outcome, "run": run_data(run),
            })

        return Response({"results": results}, status=202)
