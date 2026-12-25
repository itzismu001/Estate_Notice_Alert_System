from django.urls import path

from properties import property_draft_api as api


urlpatterns = [
    path(
        "",
        api.PropertyDraftListView.as_view(),
        name="property-draft-list",
    ),
    path(
        "<int:pk>/",
        api.PropertyDraftDetailView.as_view(),
        name="property-draft-detail",
    ),
    path(
        "<int:pk>/submit/",
        api.PropertyDraftSubmitView.as_view(),
        name="property-draft-submit",
    ),
    path(
        "<int:pk>/review/",
        api.PropertyDraftReviewView.as_view(),
        name="property-draft-review",
    ),
    path(
        "<int:pk>/documents/",
        api.PropertyDraftDocumentsView.as_view(),
        name="property-draft-documents",
    ),
    path(
        "<int:pk>/documents/<int:doc_id>/remove/",
        api.PropertyDraftDocumentRemoveView.as_view(),
        name="property-draft-document-remove",
    ),
    path(
        "<int:pk>/documents/<int:doc_id>/download/",
        api.PropertyDraftDocumentDownloadView.as_view(),
        name="property-draft-document-download",
    ),
    path(
        "<int:pk>/history/",
        api.PropertyDraftHistoryView.as_view(),
        name="property-draft-history",
    ),
]
