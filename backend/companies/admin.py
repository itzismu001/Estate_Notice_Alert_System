from django.contrib import admin

from .models import Company, CompanyMembership


class CompanyMembershipInline(admin.TabularInline):
    model = CompanyMembership
    extra = 0
    raw_id_fields = ["user"]
    readonly_fields = ["created_at", "updated_at"]


@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):

    list_display = [
        "company_code",
        "name",
        "contact_person",
        "phone",
        "city",
        "status",
        "created_at",
    ]

    search_fields = [
        "company_code",
        "name",
        "contact_person",
        "email",
        "phone",
    ]

    list_filter = ["status", "state", "city"]

    readonly_fields = [
        "created_by",
        "created_at",
        "updated_at",
    ]

    inlines = [CompanyMembershipInline]

    fieldsets = (
        ("Company Information", {
            "fields": (
                "company_code",
                "name",
                "registration_number",
                "status",
            )
        }),
        ("Authorized Representative", {
            "fields": (
                "contact_person",
                "email",
                "phone",
            )
        }),
        ("Office Address", {
            "fields": (
                "address",
                "city",
                "state",
                "postal_code",
            )
        }),
        ("Additional Information", {
            "fields": ("notes",)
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


from . import contact_admin  # noqa: F401
