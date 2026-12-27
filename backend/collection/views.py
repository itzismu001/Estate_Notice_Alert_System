from django.db import connection

from rest_framework import mixins, status, viewsets
from rest_framework.permissions import IsAdminUser
from rest_framework.decorators import action
from rest_framework.response import Response

from .models import CollectionRun, ScheduledCollectionSource

from .serializers import (
    CollectionRunSerializer,
    CollectionRunCreateSerializer,
    ScheduledCollectionSourceSerializer,
)

from .tasks import execute_collection_run_task

from collection.services.collection_requests import (
    create_manual_collection_request,
)

from collection.services.collection_dispatch_requests import (
    create_collection_dispatch,
    publish_collection_dispatch,
)


class CollectionRunViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):

    queryset = CollectionRun.objects.all().order_by(
        "-started_at"
    )

    serializer_class = CollectionRunSerializer

    permission_classes = [IsAdminUser]

    def get_serializer_class(self):

        if self.action == "create":

            return CollectionRunCreateSerializer

        return CollectionRunSerializer

    def create(self, request, *args, **kwargs):

        serializer = self.get_serializer(
            data=request.data
        )

        serializer.is_valid(
            raise_exception=True
        )

        pdf_list = serializer.validated_data[
            "pdf_list"
        ]

        # Publication must occur after the persistent
        # request transaction has committed.

        if (
            connection.in_atomic_block
            or not connection.get_autocommit()
        ):

            return Response(
                {
                    "detail": (
                        "Collection publication requires "
                        "an autocommit request context."
                    )
                },
                status=(
                    status.HTTP_503_SERVICE_UNAVAILABLE
                ),
            )

        collection_run = (
            create_manual_collection_request(
                pdf_list
            )
        )

        dispatch, _ = create_collection_dispatch(collection_run.id)
        if dispatch is None:
            return Response(
                {"detail": "Collection dispatch could not be created."},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        dispatch, published = publish_collection_dispatch(
            dispatch.id, execute_collection_run_task
        )
        if not published:
            collection_run.refresh_from_db()

            response_data = dict(
                CollectionRunSerializer(
                    collection_run
                ).data
            )

            response_data["publication_outcome"] = dispatch.status

            return Response(
                response_data,
                status=(
                    status.HTTP_503_SERVICE_UNAVAILABLE
                    if dispatch.status == "EXHAUSTED"
                    else status.HTTP_202_ACCEPTED
                ),
            )

        collection_run.refresh_from_db()

        response_data = dict(
            CollectionRunSerializer(
                collection_run
            ).data
        )

        response_data["publication_outcome"] = dispatch.status

        return Response(
            response_data,
            status=status.HTTP_202_ACCEPTED,
        )

    @action(detail=True, methods=["post"], permission_classes=[IsAdminUser])
    def recover(self, request, pk=None):
        from collection.services.collection_recovery import recover_abandoned_collection_attempt
        run = self.get_object()
        attempt = run.execution_attempts.order_by("-retry_count", "-id").first()
        if attempt is None:
            return Response({"detail": "No execution attempt can be recovered."}, status=status.HTTP_409_CONFLICT)
        try:
            stale_seconds = request.data.get("stale_seconds", 300)
            if type(stale_seconds) is not int:
                raise ValueError("stale_seconds must be an integer.")
            result = recover_abandoned_collection_attempt(
                run.id, attempt.id, attempt.execution_token,
                stale_seconds=stale_seconds, dry_run=False,
            )
        except ValueError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result, status=status.HTTP_200_OK if result.get("recovered") else status.HTTP_409_CONFLICT)

    @action(detail=True, methods=["post"], url_path="recover-dispatch", permission_classes=[IsAdminUser])
    def recover_dispatch(self, request, pk=None):
        from collection.services.collection_recovery import recover_interrupted_collection_dispatch
        run = self.get_object()
        dispatch = run.dispatches.order_by("-created_at", "-id").first()
        if dispatch is None:
            return Response({"detail": "No dispatch exists for this collection run."}, status=status.HTTP_404_NOT_FOUND)
        stale_seconds = request.data.get("stale_seconds", 300)
        if type(stale_seconds) is not int:
            return Response({"detail": "stale_seconds must be an integer."}, status=status.HTTP_400_BAD_REQUEST)
        try:
            result = recover_interrupted_collection_dispatch(
                dispatch.id, stale_seconds=stale_seconds, dry_run=False,
            )
        except ValueError as error:
            return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(result, status=status.HTTP_200_OK if result.get("changed") else status.HTTP_409_CONFLICT)


class ScheduledCollectionSourceViewSet(viewsets.ModelViewSet):
    queryset = ScheduledCollectionSource.objects.select_related("source").all()
    serializer_class = ScheduledCollectionSourceSerializer
    permission_classes = [IsAdminUser]
