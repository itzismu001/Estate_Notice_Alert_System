import logging
import tempfile
from pathlib import Path

import pymupdf

from django.db import transaction
from django.utils import timezone

from rest_framework import serializers, status
from rest_framework.authentication import SessionAuthentication
from rest_framework.permissions import IsAdminUser
from rest_framework.parsers import MultiPartParser, FormParser
from rest_framework.response import Response
from rest_framework.views import APIView

from sources.models import Source
from collection.models import CollectionRun

from collection.services.pdf_registration import (
    register_pdf_file,
    MAX_DOWNLOAD_BYTES,
)


logger = logging.getLogger(__name__)


class NewspaperUploadSerializer(serializers.Serializer):

    source = serializers.PrimaryKeyRelatedField(
        queryset=Source.objects.filter(
            is_active=True,
            source_type=Source.SourceType.NEWSPAPER,
        )
    )

    title = serializers.CharField(max_length=500)

    publication_date = serializers.DateField()

    file = serializers.FileField()

    def validate_file(self, uploaded_file):

        if uploaded_file.size > MAX_DOWNLOAD_BYTES:
            raise serializers.ValidationError(
                "PDF must not exceed 100 MB."
            )

        if Path(uploaded_file.name).suffix.lower() != ".pdf":
            raise serializers.ValidationError(
                "Only PDF files are supported."
            )

        signature = uploaded_file.read(5)
        uploaded_file.seek(0)

        if signature != b"%PDF-":
            raise serializers.ValidationError(
                "Invalid PDF file."
            )

        return uploaded_file


class NewspaperUploadView(APIView):

    authentication_classes = [SessionAuthentication]

    permission_classes = [IsAdminUser]

    parser_classes = [
        MultiPartParser,
        FormParser,
    ]

    def post(self, request):

        serializer = NewspaperUploadSerializer(
            data=request.data
        )

        serializer.is_valid(raise_exception=True)

        data = serializer.validated_data

        uploaded_file = data["file"]

        try:

            with tempfile.TemporaryDirectory(
                prefix="estate-upload-"
            ) as directory:

                temporary_path = (
                    Path(directory) / "newspaper.pdf"
                )

                with temporary_path.open("wb") as output:

                    for chunk in uploaded_file.chunks():
                        output.write(chunk)

                try:

                    with pymupdf.open(temporary_path) as pdf:

                        if pdf.needs_pass:
                            return Response(
                                {
                                    "detail":
                                    "Encrypted PDFs are not supported."
                                },
                                status=status.HTTP_400_BAD_REQUEST,
                            )

                        page_count = pdf.page_count

                        if page_count < 1:
                            return Response(
                                {"detail": "PDF has no pages."},
                                status=status.HTTP_400_BAD_REQUEST,
                            )

                except (
                    pymupdf.FileDataError,
                    RuntimeError,
                    ValueError,
                ):

                    return Response(
                        {"detail": "Unable to read the PDF."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )

                with transaction.atomic():

                    collection_run = (
                        CollectionRun.objects.create(
                            status="RUNNING",
                            started_at=timezone.now(),
                        )
                    )

                    document, duplicate = register_pdf_file(
                        source=data["source"],
                        collection_run=collection_run,
                        input_path=temporary_path,
                        title=data["title"],
                        publication_date=data["publication_date"],
                        auto_dispatch=True,
                    )

                    collection_run.status = "COMPLETED"
                    collection_run.finished_at = timezone.now()

                    collection_run.total_documents = 1
                    collection_run.successful_documents = 1
                    collection_run.failed_documents = 0

                    collection_run.save(
                        update_fields=[
                            "status",
                            "finished_at",
                            "total_documents",
                            "successful_documents",
                            "failed_documents",
                        ]
                    )

            document.refresh_from_db()

            return Response(
                {
                    "message": (
                        "Existing newspaper identified."
                        if duplicate
                        else "Newspaper registered for processing."
                    ),
                    "document_id": document.id,
                    "collection_run_id": collection_run.id,
                    "title": document.title,
                    "duplicate": duplicate,
                    "page_count": page_count,
                    "status": document.status,
                },
                status=(
                    status.HTTP_200_OK
                    if duplicate
                    else status.HTTP_201_CREATED
                ),
            )

        except ValueError as error:

            return Response(
                {"detail": str(error)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        except Exception:

            logger.exception(
                "Newspaper upload failed."
            )

            return Response(
                {
                    "detail":
                    "Newspaper registration failed."
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )
