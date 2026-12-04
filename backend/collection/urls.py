
from rest_framework.routers import DefaultRouter

from .views import CollectionRunViewSet, ScheduledCollectionSourceViewSet


router = DefaultRouter()

router.register(
    "collection-runs",
    CollectionRunViewSet,
    basename="collection-run"
)

router.register(
    "scheduled-collection-sources",
    ScheduledCollectionSourceViewSet,
    basename="scheduled-collection-source",
)

urlpatterns = router.urls
