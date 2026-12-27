from rest_framework.routers import DefaultRouter

from searches.views import SavedSearchViewSet, SavedSearchCriteriaViewSet, SavedSearchMatchViewSet

router = DefaultRouter()
router.register("saved-searches", SavedSearchViewSet, basename="saved-search")
router.register("saved-search-criteria", SavedSearchCriteriaViewSet, basename="saved-search-criteria")
router.register("saved-search-matches", SavedSearchMatchViewSet, basename="saved-search-match")

urlpatterns = router.urls
