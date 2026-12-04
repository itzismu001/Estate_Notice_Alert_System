from rest_framework import serializers

from notices.models import NoticeExtractionEvidence


class NoticeExtractionEvidenceSerializer(
    serializers.ModelSerializer
):

    page_number = serializers.IntegerField(
        source="notice_page.document_page.page_number",
        read_only=True,
    )

    class Meta:

        model = NoticeExtractionEvidence

        fields = [
            "id",
            "notice_page",
            "page_number",
            "schema_version",
            "pipeline_version",
            "language",
            "decision",
            "notice_category",
            "payload",
            "payload_hash",
            "created_at",
        ]

        read_only_fields = fields
