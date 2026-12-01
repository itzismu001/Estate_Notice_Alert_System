"""Restricted customer-facing notice serializers."""

from rest_framework import serializers

from notices.models import Notice


PROPERTY_DISCLAIMER = (
    "This notice represents a potential property-related "
    "match. It does not establish property ownership, "
    "clear title or verified legal status."
)


class CustomerNoticeSerializer(serializers.ModelSerializer):

    requires_property_verification = (
        serializers.SerializerMethodField()
    )

    property_identity_verified = (
        serializers.SerializerMethodField()
    )

    disclaimer = serializers.SerializerMethodField()

    class Meta:
        model = Notice

        fields = (
            "id",
            "notice_type",
            "created_at",
            "requires_property_verification",
            "property_identity_verified",
            "disclaimer",
        )

        read_only_fields = fields

    def to_representation(self, instance):

        if instance.status != Notice.Status.APPROVED:

            raise serializers.ValidationError(
                "Notice is not available."
            )

        return super().to_representation(instance)

    def get_requires_property_verification(self, obj):
        return True

    def get_property_identity_verified(self, obj):
        return False

    def get_disclaimer(self, obj):
        return PROPERTY_DISCLAIMER
