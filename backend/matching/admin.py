from django.contrib import admin
from django.urls import path, reverse
from django.utils.html import format_html

from monitoring.match_review_admin import match_review_view, can_review

from .models import PropertyMatch, PropertyMatchEvidence


class MatchEvidenceInline(admin.StackedInline):

    model = PropertyMatchEvidence

    extra = 0

    can_delete = False

    readonly_fields = [
        "field_name",
        "registered_value",
        "extracted_value",
        "normalized_registered_value",
        "normalized_extracted_value",
        "comparison_status",
        "source_text",
        "explanation",
        "created_at",
    ]

    fields = readonly_fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(PropertyMatch)
class PropertyMatchAdmin(admin.ModelAdmin):

    def get_urls(self,):
        return [
            path(
                "<int:pk>/review/",
                self.admin_site.admin_view(match_review_view),
                name="monitoring_property_match_review",
            ),
        ] + super().get_urls()

    def get_list_display(self, request):
        fields = list(super().get_list_display(request))

        if can_review(request):
            fields.append("review_link")

        return fields

    @admin.display(description="Review")
    def review_link(self, obj):
        url = reverse(
            "admin:monitoring_property_match_review",
            kwargs={"pk": obj.pk},
        )

        return format_html('<a href="{}">Inspect / Review</a>', url)


    list_display = [
        "id",
        "property",
        "notice_id",
        "match_level",
        "match_score",
        "review_status",
        "created_at",
    ]

    list_filter = [
        "match_level",
        "review_status",
        "created_at",
    ]

    search_fields = [
        "property__property_code",
        "property__project_name",
        "property__company__name",
        "notice__title",
    ]

    list_select_related = [
        "property",
        "property__company",
        "notice",
    ]

    readonly_fields = [
        "property",
        "notice",
        "match_level",
        "match_score",
        "review_status",
        "matched_fields",
        "conflicting_fields",
        "missing_fields",
        "match_summary",
        "algorithm_version",
        "created_at",
        "updated_at",
    ]

    inlines = [MatchEvidenceInline]

    actions = None

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

from . import schedule_admin  # noqa: E402,F401
