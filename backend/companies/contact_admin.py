"""Internal contact administration and read-only consent audit."""

from django.contrib import admin, messages
from django.core.exceptions import (
    PermissionDenied,
    ValidationError,
)
from django.db import IntegrityError, transaction
from django.http import HttpResponseRedirect

from companies.models import (
    Company,
    CompanyContact,
    CompanyContactConsent,
    CompanyContactConsentHistory,
)

from companies.services.contact_consent import (
    update_company_contact,
)


def can_view_contacts(request):

    user = request.user

    return (
        user.is_authenticated
        and user.is_active
        and user.is_staff
        and user.has_perms([
            "companies.view_company",
            "companies.view_companycontact",
        ])
    )


@admin.register(CompanyContact)
class CompanyContactAdmin(admin.ModelAdmin):

    list_display = [
        "name",
        "company",
        "designation",
        "email",
        "phone_number",
        "is_active",
        "updated_at",
    ]

    list_filter = [
        "is_active",
        "company",
    ]

    search_fields = [
        "name",
        "designation",
        "company__name",
        "email",
        "phone_number",
    ]

    list_select_related = ["company"]

    readonly_fields = [
        "created_by",
        "updated_by",
        "created_at",
        "updated_at",
    ]

    actions = None

    fieldsets = (
        ("Contact information", {
            "fields": (
                "company",
                "name",
                "designation",
            ),
        }),
        ("Notification destinations", {
            "fields": (
                "email",
                "phone_number",
            ),
        }),
        ("Management", {
            "fields": (
                "is_active",
                "notes",
            ),
        }),
        ("Audit information", {
            "fields": (
                "created_by",
                "updated_by",
                "created_at",
                "updated_at",
            ),
        }),
    )

    def has_module_permission(self, request):

        return can_view_contacts(request)

    def has_view_permission(self, request, obj=None):

        return can_view_contacts(request)

    def has_add_permission(self, request):

        return (
            can_view_contacts(request)
            and super().has_add_permission(request)
        )

    def has_change_permission(self, request, obj=None):

        return (
            can_view_contacts(request)
            and super().has_change_permission(request, obj)
        )

    def has_delete_permission(self, request, obj=None):

        return False

    def get_readonly_fields(self, request, obj=None):

        fields = list(super().get_readonly_fields(request, obj))

        if obj is not None:

            fields.append("company")

        return fields

    @transaction.atomic
    def save_model(self, request, obj, form, change):

        if not change:

            Company.objects.select_for_update().get(
                pk=obj.company_id,
            )

            obj.created_by = request.user
            obj.updated_by = request.user

            obj.save()

        else:

            allowed_fields = {
                "name",
                "designation",
                "email",
                "phone_number",
                "is_active",
                "notes",
            }

            changes = {
                field: form.cleaned_data[field]
                for field in form.changed_data
                if field in allowed_fields
            }

            update_company_contact(
                contact_id=obj.pk,
                actor=request.user,
                changes=changes,
            )

            obj.refresh_from_db()

    def changeform_view(
        self,
        request,
        object_id=None,
        form_url="",
        extra_context=None,
    ):

        try:

            return super().changeform_view(
                request,
                object_id,
                form_url,
                extra_context,
            )

        except PermissionError as exc:

            raise PermissionDenied(str(exc)) from exc

        except (IntegrityError, ValidationError):

            self.message_user(
                request,
                "Contact could not be saved. "
                "Check the details and refresh before trying again.",
                level=messages.ERROR,
            )

            return HttpResponseRedirect(request.path)


class ReadOnlyConsentAdmin(admin.ModelAdmin):

    actions = None

    def has_module_permission(self, request):

        return self.has_view_permission(request)

    def has_view_permission(self, request, obj=None):

        return (
            can_view_contacts(request)
            and request.user.has_perm(
                "companies.view_companycontactconsent"
            )
            and request.user.has_perm(
                f"companies.view_{self.model._meta.model_name}"
            )
        )

    def has_add_permission(self, request):

        return False

    def has_change_permission(self, request, obj=None):

        return False

    def has_delete_permission(self, request, obj=None):

        return False

    def get_readonly_fields(self, request, obj=None):

        return tuple(
            field.name
            for field in self.model._meta.fields
        )


@admin.register(CompanyContactConsent)
class CompanyContactConsentAdmin(ReadOnlyConsentAdmin):

    list_display = [
        "contact",
        "channel",
        "status",
        "verified_at",
        "revision",
        "updated_at",
    ]

    list_filter = [
        "channel",
        "status",
    ]

    search_fields = [
        "contact__name",
        "contact__company__name",
        "destination",
    ]

    list_select_related = [
        "contact",
        "contact__company",
    ]


@admin.register(CompanyContactConsentHistory)
class CompanyContactConsentHistoryAdmin(ReadOnlyConsentAdmin):

    list_display = [
        "consent",
        "action",
        "revision",
        "previous_status",
        "new_status",
        "actor",
        "created_at",
    ]

    list_filter = [
        "action",
        "new_status",
    ]

    search_fields = [
        "consent__contact__name",
        "consent__contact__company__name",
        "actor__username",
    ]

    list_select_related = [
        "consent",
        "actor",
    ]
