from rest_framework import serializers

from searches.models import SavedSearch, SavedSearchCriteria, SavedSearchMatch


class SavedSearchSerializer(serializers.ModelSerializer):
    user = serializers.PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = SavedSearch
        fields = ["id", "user", "name", "match_mode", "is_active", "created_at", "updated_at"]
        read_only_fields = ["id", "user", "created_at", "updated_at"]


class SavedSearchCriteriaSerializer(serializers.ModelSerializer):
    saved_search = serializers.PrimaryKeyRelatedField(queryset=SavedSearch.objects.none())

    class Meta:
        model = SavedSearchCriteria
        fields = ["id", "saved_search", "field_type", "match_type", "search_value", "created_at"]
        read_only_fields = ["id", "created_at"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        request = self.context.get("request")
        if request and request.user.is_authenticated:
            self.fields["saved_search"].queryset = SavedSearch.objects.filter(user=request.user)


class SavedSearchMatchSerializer(serializers.ModelSerializer):
    notice = serializers.SerializerMethodField()

    def get_notice(self, obj):
        return {
            "id": obj.notice_id,
            "title": obj.notice.title,
            "notice_type": obj.notice.notice_type,
            "summary": obj.notice.summary,
            "notice_text": obj.notice.notice_text,
            "confidence": obj.notice.confidence,
            "entities": list(obj.notice.entities.values("entity_type", "value", "confidence")),
        }

    class Meta:
        model = SavedSearchMatch
        fields = [
            "id",
            "saved_search",
            "notice",
            "matched_criteria",
            "matched_at",
            "verification_status",
        ]
        read_only_fields = fields
