from rest_framework import serializers

from .models import CollectionRun, ScheduledCollectionSource

from sources.models import Source


class CollectionPDFSerializer(serializers.Serializer):

    source_id = serializers.IntegerField(
        min_value=1
    )

    pdf_url = serializers.URLField(
        max_length=1000
    )

    title = serializers.CharField(
        max_length=500
    )

    publication_date = serializers.DateField(
        required=False,
        allow_null=True,
    )

    def validate_source_id(self, value):

        if not Source.objects.filter(
            id=value,
            is_active=True,
        ).exists():

            raise serializers.ValidationError(
                "Source does not exist or is inactive."
            )

        return value


class CollectionRunCreateSerializer(
    serializers.Serializer
):

    pdf_list = CollectionPDFSerializer(
        many=True,
        allow_empty=False,
    )


class CollectionRunSerializer(
    serializers.ModelSerializer
):

    has_persistent_request = (
        serializers.SerializerMethodField()
    )

    def get_has_persistent_request(self, obj):

        return (
            obj.request_type
            != CollectionRun.RequestType.LEGACY
            and obj.request_payload is not None
        )

    class Meta:

        model = CollectionRun

        fields = [
            "id",
            "request_type",
            "request_schema_version",
            "has_persistent_request",
            "started_at",
            "execution_started_at",
            "heartbeat_enabled",
            "heartbeat_at",
            "worker_hostname",
            "celery_task_id",
            "ownership_revoked_at",
            "finished_at",
            "status",
            "total_documents",
            "successful_documents",
            "failed_documents",
            "error_message",
        ]

        read_only_fields = fields


class ScheduledCollectionSourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ScheduledCollectionSource
        fields = ["id", "source", "provider", "collection_time", "timezone", "is_enabled", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate(self, attrs):
        instance = self.instance or ScheduledCollectionSource()
        for field, value in attrs.items():
            setattr(instance, field, value)
        try:
            instance.full_clean()
        except Exception as error:
            raise serializers.ValidationError(getattr(error, "message_dict", str(error))) from error
        return attrs
