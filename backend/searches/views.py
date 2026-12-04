from rest_framework import viewsets
from rest_framework.permissions import IsAuthenticated

from searches.models import SavedSearch, SavedSearchCriteria, SavedSearchMatch
from searches.serializers import SavedSearchSerializer, SavedSearchCriteriaSerializer, SavedSearchMatchSerializer


class SavedSearchViewSet(viewsets.ModelViewSet):
    serializer_class = SavedSearchSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return SavedSearch.objects.filter(user=self.request.user).order_by("-created_at")

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    def perform_update(self, serializer):
        was_active = serializer.instance.is_active
        previous_mode = serializer.instance.match_mode
        search = serializer.save()
        if search.is_active and (not was_active or search.match_mode != previous_mode):
            from searches.services import refresh_saved_search
            refresh_saved_search(search.id)


class SavedSearchCriteriaViewSet(viewsets.ModelViewSet):
    serializer_class = SavedSearchCriteriaSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return SavedSearchCriteria.objects.filter(saved_search__user=self.request.user).select_related("saved_search")

    def perform_create(self, serializer):
        criterion = serializer.save()
        from searches.services import refresh_saved_search
        refresh_saved_search(criterion.saved_search_id)

    def perform_update(self, serializer):
        previous_search_id = serializer.instance.saved_search_id
        criterion = serializer.save()
        from searches.services import refresh_saved_search
        refresh_saved_search(previous_search_id)
        if criterion.saved_search_id != previous_search_id:
            refresh_saved_search(criterion.saved_search_id)

    def perform_destroy(self, instance):
        search_id = instance.saved_search_id
        instance.delete()
        from searches.services import refresh_saved_search
        refresh_saved_search(search_id)


class SavedSearchMatchViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = SavedSearchMatchSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return SavedSearchMatch.objects.filter(
            saved_search__user=self.request.user,
            saved_search__is_active=True,
            notice__status="APPROVED",
            is_current=True,
        ).select_related("notice", "saved_search").prefetch_related("notice__entities")
