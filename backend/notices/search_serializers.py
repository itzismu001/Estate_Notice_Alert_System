from rest_framework import serializers

from notices.services.property_search import (
    ALLOWED_FIELDS,
    ALLOWED_MATCH_TYPES,
    ALLOWED_MATCH_MODES,
    MAX_CRITERIA,
    MAX_SEARCH_LENGTH,
    SearchCriterion,
)


class SearchCriterionSerializer(serializers.Serializer):

    field_type = serializers.ChoiceField(
        choices=sorted(ALLOWED_FIELDS)
    )

    match_type = serializers.ChoiceField(
        choices=sorted(ALLOWED_MATCH_TYPES),
        default="EXACT",
    )

    search_value = serializers.CharField(
        max_length=MAX_SEARCH_LENGTH,
        allow_blank=False,
        trim_whitespace=True,
    )

    def validate(self, attrs):

        try:
            SearchCriterion(**attrs)

        except ValueError as exc:
            raise serializers.ValidationError(str(exc))

        return attrs


class PropertySearchSerializer(serializers.Serializer):

    match_mode = serializers.ChoiceField(
        choices=sorted(ALLOWED_MATCH_MODES),
        default="ALL",
    )

    criteria = SearchCriterionSerializer(
        many=True,
        allow_empty=False,
        max_length=MAX_CRITERIA,
    )

    notice_type = serializers.CharField(
        max_length=100,
        required=False,
        allow_blank=False,
    )

    page = serializers.IntegerField(
        min_value=1,
        default=1,
    )

    page_size = serializers.IntegerField(
        min_value=1,
        max_value=100,
        default=20,
    )

    def validate_criteria(self, criteria):

        from notices.services.search_normalizer import (
            normalize_search_value,
        )

        seen = set()

        for criterion in criteria:

            key = (
                criterion["field_type"],
                criterion["match_type"],
                normalize_search_value(
                    criterion["field_type"],
                    criterion["search_value"],
                ),
            )

            if key in seen:
                raise serializers.ValidationError(
                    "Duplicate search criteria are not allowed."
                )

            seen.add(key)

        return criteria
