from django.contrib import admin
from .models import WhatsAppSubscription, NotificationLog


@admin.register(WhatsAppSubscription)
class WhatsAppSubscriptionAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "user",
        "phone_number",
        "is_opted_in",
        "is_verified",
        "is_active",
        "created_at",
    )

    list_filter = (
        "is_opted_in",
        "is_verified",
        "is_active",
        "created_at",
    )

    search_fields = (
        "phone_number",
        "user__username",
        "user__email",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    ordering = ("-created_at",)


@admin.register(NotificationLog)
class NotificationLogAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "subscription",
        "notice",
        "status",
        "provider_message_id",
        "sent_at",
        "delivered_at",
        "created_at",
    )

    list_filter = (
        "status",
        "created_at",
    )

    search_fields = (
        "subscription__phone_number",
        "notice__title",
        "provider_message_id",
    )

    readonly_fields = (
        "created_at",
        "updated_at",
    )

    ordering = ("-created_at",)


from notifications.models import (
    CompanyAlertDelivery,
    CompanyAlertDeliveryHistory,
)


class ReadOnlyDeliveryAdmin(admin.ModelAdmin):
    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(CompanyAlertDelivery)
class CompanyAlertDeliveryAdmin(ReadOnlyDeliveryAdmin):
    list_display = (
        "id",
        "alert",
        "channel",
        "status",
        "attempt_count",
        "created_at",
    )

    list_filter = ("status", "channel")

    search_fields = (
        "alert__company__name",
        "alert__match__property__property_code",
    )


@admin.register(CompanyAlertDeliveryHistory)
class CompanyAlertDeliveryHistoryAdmin(ReadOnlyDeliveryAdmin):
    list_display = (
        "id",
        "delivery",
        "action",
        "previous_status",
        "new_status",
        "created_at",
    )

    list_filter = ("action", "new_status")
