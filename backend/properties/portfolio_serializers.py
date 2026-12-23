from rest_framework import serializers
from companies.models import Company
from .models import Property, PropertyIdentifier


class StrictSerializer(serializers.ModelSerializer):
    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            blocked = set(data) - {k for k, v in self.fields.items() if not v.read_only}
            if blocked:
                raise serializers.ValidationError({k: "This field is not writable." for k in blocked})
        return super().to_internal_value(data)


class CompanySerializer(StrictSerializer):
    class Meta:
        model = Company
        fields = ("id", "company_code", "name", "registration_number", "contact_person",
                  "email", "phone", "address", "city", "state", "postal_code", "status", "notes")

    def validate_company_code(self, value):
        code = value.upper()
        if len(code) > 50 or Company.objects.filter(company_code=code).exists():
            raise serializers.ValidationError("Invalid or duplicate company code.")
        return code


class IdentifierSerializer(StrictSerializer):
    class Meta:
        model = PropertyIdentifier
        fields = ("identifier_type", "value", "hissa_number")

    def validate(self, attrs):
        if attrs.get("hissa_number") and attrs["identifier_type"] != "SURVEY":
            raise serializers.ValidationError("Only survey numbers can have a Hissa.")
        return attrs


class PortfolioSerializer(StrictSerializer):
    company_name = serializers.CharField(source="company.name", read_only=True)
    identifiers = IdentifierSerializer(many=True, read_only=True)

    class Meta:
        model = Property
        fields = ("id", "company", "company_name", "property_code", "project_name",
                  "property_type", "state", "district", "taluk", "hobli", "village",
                  "locality", "address", "postal_code", "land_extent", "area_unit",
                  "original_extent_text", "monitoring_status", "identifiers")
        read_only_fields = ("monitoring_status",)


class StaffPropertySerializer(PortfolioSerializer):
    identifiers = IdentifierSerializer(many=True, required=False, max_length=100)

    class Meta(PortfolioSerializer.Meta):
        fields = PortfolioSerializer.Meta.fields + (
            "current_owner", "previous_owner", "sale_deed_number", "purchase_date",
            "registration_date", "sub_registrar_office", "east_boundary", "west_boundary",
            "north_boundary", "south_boundary", "notes",
        )

    def get_fields(self):
        fields = super().get_fields()
        if self.instance is not None:
            for field in ("property_code", "company", "identifiers"):
                fields[field].read_only = True
        return fields

    def validate_identifiers(self, rows):
        keys = {(i["identifier_type"], i["value"], i.get("hissa_number", "")) for i in rows}
        if len(keys) != len(rows):
            raise serializers.ValidationError("Duplicate identifier.")
        return rows

    def create(self, validated_data):
        rows = validated_data.pop("identifiers", [])
        record = Property.objects.create(**validated_data)
        for values in rows:
            PropertyIdentifier.objects.create(property=record, **values)
        return record
