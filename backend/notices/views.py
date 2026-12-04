

from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from .models import Notice, ReviewHistory
from .serializers import NoticeSerializer
from .search_api import execute_property_search
from .correction_api import execute_entity_correction

from .inspection_api import (
    retrieve_notice_entities,
    retrieve_notice_evidence,
)


class NoticeViewSet(viewsets.ReadOnlyModelViewSet):

    queryset = Notice.objects.prefetch_related(
        "entities",
        "review_history",
        "notice_pages",
    ).select_related(
        "reviewed_by"
    ).all().order_by("-created_at")

    serializer_class = NoticeSerializer

    permission_classes = [IsAdminUser]

    @action(
        detail=True,
        methods=["patch"],
        url_path="correct-entity",
    )
    def correct_entity(self, request, pk=None):

        notice = self.get_object()

        return execute_entity_correction(
            request,
            notice.id,
        )

    @action(detail=True, methods=["get"])
    def entities(self, request, pk=None):

        notice = self.get_object()

        return retrieve_notice_entities(notice)

    @action(detail=True, methods=["get"])
    def evidence(self, request, pk=None):

        notice = self.get_object()

        return retrieve_notice_evidence(notice)

    @action(
        detail=False,
        methods=["post"],
        url_path="search",
    )
    def search(self, request):

        return execute_property_search(request)

    def update_notice_status(
        self,
        request,
        notice,
        new_status,
        action_type,
    ):

        from .services.review_service import (
            review_notice,
            NoticeReviewConflict,
        )

        try:

            notice = review_notice(
                notice_id=notice.id,
                reviewer=request.user,
                new_status=new_status,
                comments=request.data.get("comments", ""),
            )

        except NoticeReviewConflict as exc:

            notice.refresh_from_db()

            return Response(
                {
                    "error": str(exc),
                    "current_status": notice.status,
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        except ValueError as exc:

            return Response(
                {"error": str(exc)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        except PermissionError as exc:

            return Response(
                {"error": str(exc)},
                status=status.HTTP_403_FORBIDDEN,
            )

        except Notice.DoesNotExist:

            return Response(
                {"error": "Notice not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        if new_status == Notice.Status.APPROVED:
            from searches.services import match_approved_notice
            from notifications.services import queue_approved_notice_notifications
            match_approved_notice(notice.id)
            queue_approved_notice_notifications(notice.id)

        return Response(
            {
                "message": f"Notice successfully {new_status.lower()}.",
                "notice_id": notice.id,
                "status": notice.status,
                "reviewed_by": request.user.username,
                "reviewed_at": notice.reviewed_at,
            },
            status=status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):

        notice = self.get_object()

        return self.update_notice_status(
            request,
            notice,
            Notice.Status.APPROVED,
            ReviewHistory.Action.APPROVED,
        )

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):

        notice = self.get_object()

        return self.update_notice_status(
            request,
            notice,
            Notice.Status.REJECTED,
            ReviewHistory.Action.REJECTED,
        )
