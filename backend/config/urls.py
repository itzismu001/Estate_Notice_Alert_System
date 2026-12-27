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
]
