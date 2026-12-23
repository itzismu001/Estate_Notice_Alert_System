from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.http import Http404, HttpResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.views.decorators.http import require_GET

from .forms import DocumentForm
from .models import PropertyDocument


@admin.register(PropertyDocument)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("property", "category", "original_name", "size_bytes",
                    "uploaded_by", "uploaded_at", "download_link")
    list_filter = ("category", "uploaded_at")
    search_fields = ("property__property_code", "property__project_name", "reference")
    list_select_related = ("property", "uploaded_by")
    actions = None

    def get_form(self, request, obj=None, **kwargs):
        if obj is None:
            kwargs["form"] = DocumentForm
        return super().get_form(request, obj, **kwargs)

    def get_fields(self, request, obj=None):
        if obj is None:
            return DocumentForm.Meta.fields
        return ("property", "category", "reference", "document_date", "original_name",
                "size_bytes", "sha256", "uploaded_at", "uploaded_by", "download_link")

    def get_readonly_fields(self, request, obj=None):
        return self.get_fields(request, obj) if obj else ()

    def has_add_permission(self, request):
        return (super().has_add_permission(request)
                and request.user.has_perm("properties.view_property")
                and request.user.has_perm("property_files.view_propertydocument"))

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def save_model(self, request, obj, form, change):
        obj.uploaded_by = request.user
        super().save_model(request, obj, form, change)

    def get_urls(self):
        return [
            path("<int:pk>/download/",
                 self.admin_site.admin_view(require_GET(self.download)),
                 name="property_files_download")
        ] + super().get_urls()

    @admin.display(description="File")
    def download_link(self, obj):
        return format_html('<a href="{}">Download</a>',
                           reverse("admin:property_files_download", args=[obj.pk]))

    def download(self, request, pk):
        if not request.user.has_perms([
            "properties.view_property", "property_files.view_propertydocument",
            "property_files.download_propertydocument",
        ]):
            raise PermissionDenied
        obj = self.get_queryset(request).filter(pk=pk).first()
        if not obj or not self.has_view_permission(request, obj):
            raise Http404
        response = HttpResponse(bytes(obj.content), content_type="application/octet-stream")
        response["Content-Disposition"] = f'attachment; filename="document-{pk}{obj.extension}"'
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
