from django.core.exceptions import (
    ValidationError as DjangoValidationError,
    ObjectDoesNotExist,
)
from django.db import transaction
from django.shortcuts import get_object_or_404

from rest_framework import serializers
from rest_framework.authentication import SessionAuthentication
from rest_framework.response import Response
from rest_framework.views import APIView

from companies.internal_permissions import (
    InternalActionPermission,
    has_internal_permission,
)

from matching.models import ScheduleAssociationReview
from matching.services.verified_associations import (
    review_snapshot,
    record_review,
    get_verified_associations,
)

from notices.models import Notice
from notices.services.candidate_review import (
    CANDIDATE_PERMISSIONS,
    CandidateReviewConflict,
    can_review_candidates,
    candidate_review_snapshot,
    save_candidate_selection,
)


READ = (
    "notices.view_notice",
    "notices.view_noticeentity",
    "matching.view_scheduleassociationreview",
)

WRITE = READ + (
    "matching.verify_schedule_associations",
)


class CandidateSelectionSerializer(serializers.Serializer):
    candidate_key = serializers.CharField(max_length=60)
    replace_entity_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class CandidateReviewSerializer(serializers.Serializer):
    expected_digest = serializers.RegexField(regex=r"^[a-f0-9]{64}$")
    selections = CandidateSelectionSerializer(many=True, min_length=1, max_length=200)
    reason = serializers.CharField(max_length=5000, allow_blank=False)
    confirm = serializers.BooleanField()

    def validate_confirm(self, value):
        if not value:
            raise serializers.ValidationError("Confirm that the original evidence was inspected.")
        return value


class AssignmentSerializer(serializers.Serializer):

    entity_id = serializers.IntegerField(
        min_value=1,
    )

    schedule_key = serializers.CharField(
        max_length=64,
        allow_blank=False,
        trim_whitespace=True,
    )


class AssociationReviewSerializer(serializers.Serializer):

    decision = serializers.ChoiceField(
        choices=["VERIFIED", "REVOKED"],
    )

    expected_digest = serializers.RegexField(
        regex=r"^[a-f0-9]{64}$",
    )

    expected_revision = serializers.IntegerField(
        min_value=0,
    )

    assignments = AssignmentSerializer(
        many=True,
        max_length=1000,
    )

    reviewed_owner_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        default=list,
        max_length=1000,
    )

    reason = serializers.CharField(
        max_length=5000,
        allow_blank=False,
    )

    confirm = serializers.BooleanField()

    def validate(self, attrs):

        if not attrs["confirm"]:
            raise serializers.ValidationError(
                "Explicit evidence acknowledgement is required."
            )

        if attrs["decision"] == "VERIFIED" and not attrs["assignments"]:
            raise serializers.ValidationError(
                "At least one schedule assignment is required."
            )

        if attrs["decision"] == "REVOKED" and attrs["assignments"]:
            raise serializers.ValidationError(
                "Revocation must not contain assignments."
            )

        return attrs


def review_data(review):

    if review is None:
        return None

    return {
        "id": review.pk,
        "decision": review.decision,
        "assignments": review.assignments,
        "reason": review.reason,
        "reviewer_id": review.reviewer_id,
        "reviewer_username": review.reviewer.get_username(),
    }


class ScheduleAssociationView(APIView):

    authentication_classes = [SessionAuthentication]
    permission_classes = [InternalActionPermission]

    internal_permission_map = {
        "GET": READ,
        "HEAD": READ,
        "OPTIONS": READ,
        "POST": WRITE,
        "PATCH": WRITE + CANDIDATE_PERMISSIONS,
    }

    def finalize_response(self, request, response, *args, **kwargs):

        response = super().finalize_response(
            request, response, *args, **kwargs
        )

        response["Cache-Control"] = "private, no-store"

        return response

    @transaction.atomic
    def get(self, request, pk):

        notice = get_object_or_404(
            Notice.objects.select_for_update(),
            pk=pk,
        )

        can_review = has_internal_permission(
            request.user,
            "matching.verify_schedule_associations",
        )

        current = get_verified_associations(
            notice_id=notice.pk,
        )

        latest = (
            ScheduleAssociationReview.objects
            .filter(notice=notice)
            .select_related("reviewer")
            .order_by("-pk")
            .first()
        )

        digest = None
        revision = latest.pk if latest else 0

        if can_review:

            snapshot = review_snapshot(
                notice_id=notice.pk,
                reviewer=request.user,
            )

            digest = snapshot["digest"]
            revision = snapshot["revision"]
            entities = snapshot["entities"]

        else:
            entities = list(
                notice.entities.order_by("pk")
            )

        return Response({
            "notice_id": notice.pk,
            "notice_status": notice.status,
            "can_review": can_review,
            "digest": digest,
            "revision": revision,
            "current_associations": current,
            "latest_review": review_data(latest),
            "candidate_review": (
                candidate_review_snapshot(notice_id=notice.pk, reviewer=request.user)
                if can_review_candidates(request.user) else None
            ),
            "entities": [
                {
                    "id": entity.pk,
                    "entity_type": entity.entity_type,
                    "value": entity.value,
                    "confidence": entity.confidence,
                    "source_text": entity.source_text,
                }
                for entity in entities
            ],
        })

    def patch(self, request, pk):
        serializer = CandidateReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = save_candidate_selection(
                notice_id=pk, reviewer=request.user, **serializer.validated_data,
            )
        except ObjectDoesNotExist:
            return Response({"error": "Notice not found."}, status=404)
        except CandidateReviewConflict as error:
            return Response({"error": str(error)}, status=409)
        except DjangoValidationError as error:
            return Response({"error": error.messages}, status=400)
        return Response(result)

    def post(self, request, pk):

        serializer = AssociationReviewSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        values = dict(serializer.validated_data)

        values.pop("confirm")

        values["assignments"] = [
            (row["entity_id"], row["schedule_key"])
            for row in values["assignments"]
        ]

        try:

            review = record_review(
                notice_id=pk,
                reviewer=request.user,
                **values,
            )

        except ObjectDoesNotExist:
            return Response(
                {"error": "Notice not found."},
                status=404,
            )

        except DjangoValidationError as error:
            return Response(
                {"error": error.messages},
                status=400,
            )

        return Response({
            "review": review_data(review),
            "automatic_alert_allowed": False,
        })
