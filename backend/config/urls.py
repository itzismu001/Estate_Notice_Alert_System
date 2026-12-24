from django.contrib import admin
from django.urls import include, path


urlpatterns = [
    path("admin/", admin.site.urls),

    path("api/v1/", include("sources.urls")),
    path("api/v1/", include("collection.urls")),

    path("api/v1/", include("documents.urls")),
    path("api/v1/", include("notices.urls")),
    path("api/v1/", include("searches.urls")),
    path("api/v1/", include("notifications.urls")),
    path("api/v1/", include("notices.customer_urls")),
    path("api/v1/", include("notices.auth_urls")),
    path("api/v1/", include("properties.portfolio_urls")),
    path("api/v1/internal/", include("companies.internal_urls")),
]


# Estate Notice administration branding
admin.site.site_header = "Estate Notice Administration"
admin.site.site_title = "Estate Notice | Admin"
admin.site.index_title = "Property Intelligence Management"


from django.urls import include, path

urlpatterns += [
    path("api/monitoring/", include("monitoring.urls")),
]
