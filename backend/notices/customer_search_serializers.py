"""Validation for customer property search requests."""

from rest_framework import serializers

from notices.search_serializers import (
    PropertySearchSerializer,
)

from notices.services.search_normalizer import (
    IDENTIFIER_TYPES,
)


CUSTOMER_SEARCH_FIELDS = (
    IDENTIFIER_TYPES | {"LOCATION"}
)


class CustomerPropertySearchSerializer(
    PropertySearchSerializer
):

    def validate(self, attrs):

        criteria = attrs["criteria"]

        if attrs["match_mode"] != "ALL":

            raise serializers.ValidationError({
                "match_mode": "Customer searches require ALL mode."
            })

        for criterion in criteria:

            if criterion["field_type"] not in CUSTOMER_SEARCH_FIELDS:

                raise serializers.ValidationError({
                    "criteria": (
                        "This search field is restricted."
                    )
                })

        has_exact_identifier = any(
            criterion["field_type"] in IDENTIFIER_TYPES
            and criterion["match_type"] == "EXACT"
            for criterion in criteria
        )

        if not has_exact_identifier:

            raise serializers.ValidationError({
                "criteria": (
                    "At least one exact property "
                    "identifier is required."
                )
            })

        return attrs
