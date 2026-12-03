from django.db import connection

from rest_framework import mixins, status, viewsets
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response

from .models import CollectionRun

from .serializers import (
    CollectionRunSerializer,
    CollectionRunCreateSerializer,
)

from .tasks import execute_collection_run_task

from collection.services.collection_requests import (
    create_manual_collection_request,
)

from collection.services.collection_publication import (
    record_collection_publication_failure,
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

        try:

            execute_collection_run_task.delay(
                collection_run.id
            )

        except Exception as error:

            collection_run, recorded = (
                record_collection_publication_failure(
                    collection_run.id,
                    error,
                )
            )

            response_data = dict(
                CollectionRunSerializer(
                    collection_run
                ).data
            )

            response_data[
                "publication_outcome"
            ] = "UNKNOWN"

            return Response(
                response_data,
                status=(
                    status.HTTP_503_SERVICE_UNAVAILABLE
                    if recorded
                    else status.HTTP_202_ACCEPTED
                ),
            )

        collection_run.refresh_from_db()

        response_data = dict(
            CollectionRunSerializer(
                collection_run
            ).data
        )

        response_data[
            "publication_outcome"
        ] = "RETURNED_SUCCESSFULLY"

        return Response(
            response_data,
            status=status.HTTP_202_ACCEPTED,
        )
