import re

from rest_framework import serializers

from notifications.models import NotificationLog, WhatsAppSubscription


class WhatsAppSubscriptionSerializer(serializers.ModelSerializer):
    consent = serializers.BooleanField(write_only=True, required=True)
    user = serializers.PrimaryKeyRelatedField(read_only=True)
    is_opted_in = serializers.BooleanField(read_only=True)
    is_verified = serializers.BooleanField(read_only=True)
    is_active = serializers.BooleanField(read_only=True)

    class Meta:
        model = WhatsAppSubscription
        fields = ["id", "user", "phone_number", "consent", "consent_text", "is_opted_in", "is_verified", "is_active", "opted_in_at", "opted_out_at", "created_at", "updated_at"]
        read_only_fields = ["id", "user", "is_opted_in", "is_verified", "is_active", "opted_in_at", "opted_out_at", "created_at", "updated_at"]

    def validate_phone_number(self, value):
        if not re.fullmatch(r"\+[1-9]\d{7,14}", value):
            raise serializers.ValidationError("Use an international phone number in E.164 format.")
        return value

    def validate(self, attrs):
        if not attrs.get("consent"):
            raise serializers.ValidationError({"consent": "Explicit WhatsApp consent is required."})
        if not attrs.get("consent_text", "").strip():
            raise serializers.ValidationError({"consent_text": "Record the consent statement."})
        return attrs

    def create(self, validated_data):
        validated_data.pop("consent")
        from django.utils import timezone
        subscription, _ = WhatsAppSubscription.objects.get_or_create(
            user=self.context["request"].user,
            phone_number=validated_data["phone_number"],
            defaults={**validated_data, "is_opted_in": True, "opted_in_at": timezone.now()},
        )
        if subscription.opted_out_at is not None or not subscription.is_opted_in:
            subscription.consent_text = validated_data["consent_text"]
            subscription.is_opted_in = True
            subscription.is_active = True
            subscription.is_verified = False
            subscription.verified_at = None
            subscription.opted_in_at = timezone.now()
            subscription.opted_out_at = None
            subscription.save(update_fields=["consent_text", "is_opted_in", "is_active", "is_verified", "verified_at", "opted_in_at", "opted_out_at", "updated_at"])
        return subscription


class NotificationLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = NotificationLog
        fields = ["id", "notice", "status", "provider_message_id", "attempt_count", "max_attempts", "sent_at", "delivered_at", "failed_at", "error_message", "created_at", "updated_at"]
        read_only_fields = fields
