from django.contrib import admin
from django.core.exceptions import ValidationError
from django.forms.models import BaseInlineFormSet

from .models import Property, PropertyIdentifier


class PropertyIdentifierFormSet(BaseInlineFormSet):

    def clean(self):
        super().clean()

        if any(self.errors):
            return

        if (
            self.instance.monitoring_status
            == Property.MonitoringStatus.ACTIVE
        ):
            identifiers = [
                form.cleaned_data
                for form in self.forms
                if form.cleaned_data
                and not form.cleaned_data.get("DELETE")
                and form.cleaned_data.get("value")
            ]

            if not identifiers:
                raise ValidationError(
                    "At least one property identifier is required "
                    "to activate monitoring."
                )


class PropertyIdentifierInline(admin.TabularInline):

    model = PropertyIdentifier
    formset = PropertyIdentifierFormSet
    extra = 1

    fields = [
        "identifier_type",
        "value",
        "hissa_number",
        "notes",
    ]


@admin.register(Property)
class PropertyAdmin(admin.ModelAdmin):

    list_display = [
        "property_code",
        "project_name",
        "company",
        "property_type",
        "district",
        "taluk",
        "village",
        "monitoring_status",
    ]

    list_filter = [
        "monitoring_status",
        "property_type",
        "district",
        "company",
    ]

    search_fields = [
        "property_code",
        "project_name",
        "company__name",
        "current_owner",
        "previous_owner",
        "district",
        "taluk",
        "hobli",
        "village",
        "locality",
        "sale_deed_number",
        "identifiers__value",
    ]

    autocomplete_fields = ["company"]

    list_select_related = ["company"]

    readonly_fields = [
        "created_by",
        "created_at",
        "updated_at",
    ]

    inlines = [PropertyIdentifierInline]

    fieldsets = (

        ("Company and Project Information", {
            "fields": (
                "company",
                "property_code",
                "project_name",
                "property_type",
            )
        }),

        ("Ownership Information", {
            "fields": (
                "current_owner",
                "previous_owner",
            )
        }),

        ("Property Location", {
            "fields": (
                ("state", "district"),
                ("taluk", "hobli"),
                ("village", "locality"),
                "address",
                "postal_code",
            )
        }),

        ("Land Measurements", {
            "fields": (
                ("land_extent", "area_unit"),
                "original_extent_text",
            )
        }),

        ("Property Boundaries", {
            "fields": (
                "east_boundary",
                "west_boundary",
                "north_boundary",
                "south_boundary",
            )
        }),

        ("Purchase and Registration Details", {
            "fields": (
                "sale_deed_number",
                ("purchase_date", "registration_date"),
                "sub_registrar_office",
            )
        }),

        ("Monitoring Settings", {
            "fields": (
                "monitoring_status",
                "notes",
            )
        }),

        ("Audit Information", {
            "fields": (
                "created_by",
                "created_at",
                "updated_at",
            )
        }),
    )

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user

        super().save_model(request, obj, form, change)
