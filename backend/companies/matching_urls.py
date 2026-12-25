from django.urls import path

from companies import matching_api as api

urlpatterns = [
    path(
        "property-matches/",
        api.PropertyMatchListView.as_view(),
        name="internal-property-matches",
    ),
    path(
        "property-matches/<int:pk>/",
        api.PropertyMatchDetailView.as_view(),
        name="internal-property-match-detail",
    ),
    path(
        "property-matches/<int:pk>/evidence/",
        api.PropertyMatchEvidenceView.as_view(),
        name="internal-property-match-evidence",
    ),
    path(
        "property-matches/<int:pk>/history/",
        api.PropertyMatchHistoryView.as_view(),
        name="internal-property-match-history",
    ),
    path(
        "property-matches/<int:pk>/review/",
        api.PropertyMatchReviewView.as_view(),
        name="internal-property-match-review",
    ),
]
