from django.contrib import admin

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
