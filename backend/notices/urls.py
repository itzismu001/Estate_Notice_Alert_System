from django.urls import path
from .crop_api import NoticeCropView

from rest_framework.routers import DefaultRouter
from .verification_api import PropertyMatchVerificationViewSet

from .views import NoticeViewSet


router = DefaultRouter()

router.register(
    "notices",
    NoticeViewSet,
    basename="notices"
)

router.register(
    "property-match-verifications",
    PropertyMatchVerificationViewSet,
    basename="property-match-verification",
)

urlpatterns = [
    path(
        "notice-pages/<int:page_id>/crop/",
        NoticeCropView.as_view(),
        name="notice-crop",
    ),
] + router.urls
