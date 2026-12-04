from .workspace import newspaper_workspace
from django.urls import path
from .upload_api import NewspaperUploadView

from rest_framework.routers import DefaultRouter

from .views import (
    SourceDocumentViewSet,
    DocumentPageViewSet,
    ProcessingJobViewSet,
)


router = DefaultRouter()

router.register(
    "documents",
    SourceDocumentViewSet,
    basename="documents"
)

router.register(
    "document-pages",
    DocumentPageViewSet,
    basename="document-pages"
)

router.register(
    "processing-jobs",
    ProcessingJobViewSet,
    basename="processing-jobs"
)


urlpatterns = [
    path(
        "documents/workspace/",
        newspaper_workspace,
        name="newspaper-workspace",
    ),
    path(
        "documents/upload/",
        NewspaperUploadView.as_view(),
        name="newspaper-upload",
    ),
] + router.urls
