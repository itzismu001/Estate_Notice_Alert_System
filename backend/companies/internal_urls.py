from rest_framework.routers import DefaultRouter

from companies.internal_api import InternalCompanyViewSet

router = DefaultRouter()

router.register(
    "companies",
    InternalCompanyViewSet,
    basename="internal-companies",
)

urlpatterns = router.urls
