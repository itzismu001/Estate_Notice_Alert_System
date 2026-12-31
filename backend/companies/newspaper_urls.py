from django.urls import path

from companies import newspaper_api as api
from companies.newspaper_collection_api import InternalCollectExtractView
from companies.secondary_ocr_api import InternalSecondaryOCRPreviewView
from companies.identifier_correction_api import InternalIdentifierCorrectionView


urlpatterns = [

    path("collect-extract/", InternalCollectExtractView.as_view(), name="internal-collect-extract"),

    path(
        "collection-runs/",
        api.InternalCollectionListView.as_view(),
        name="internal-collection-list",
    ),

    path(
        "newspapers/",
        api.InternalNewspaperListView.as_view(),
        name="internal-newspaper-list",
    ),

    path(
        "newspapers/<int:pk>/",
        api.InternalNewspaperDetailView.as_view(),
        name="internal-newspaper-detail",
    ),

    path(
        "newspapers/<int:pk>/pages/",
        api.InternalNewspaperPagesView.as_view(),
        name="internal-newspaper-pages",
    ),

    path(
        "newspapers/<int:pk>/pages/<int:page_id>/",
        api.InternalNewspaperPageDetailView.as_view(),
        name="internal-newspaper-page-detail",
    ),

    path(
        "newspapers/<int:pk>/jobs/",
        api.InternalNewspaperJobsView.as_view(),
        name="internal-newspaper-jobs",
    ),

    path(
        "notices/",
        api.InternalNoticeListView.as_view(),
        name="internal-notice-list",
    ),

    path(
        "notices/<int:pk>/",
        api.InternalNoticeDetailView.as_view(),
        name="internal-notice-detail",
    ),

    path(
        "notices/<int:pk>/pages/",
        api.InternalNoticeRelatedView.as_view(
            resource="pages",
        ),
        name="internal-notice-pages",
    ),

    path(
        "notices/<int:pk>/entities/",
        api.InternalNoticeRelatedView.as_view(
            resource="entities",
        ),
        name="internal-notice-entities",
    ),

    path(
        "notices/<int:pk>/evidence/",
        api.InternalNoticeRelatedView.as_view(
            resource="evidence",
        ),
        name="internal-notice-evidence",
    ),

    path(
        "notices/<int:pk>/history/",
        api.InternalNoticeRelatedView.as_view(
            resource="history",
        ),
        name="internal-notice-history",
    ),

]

from companies.newspaper_review_api import (
    InternalNoticeCropView,
    InternalNoticeReviewView,
)

urlpatterns += [
    path(
        "notices/<int:pk>/pages/<int:page_id>/crop/",
        InternalNoticeCropView.as_view(),
        name="internal-notice-crop",
    ),
    path(
        "notices/<int:pk>/review/",
        InternalNoticeReviewView.as_view(),
        name="internal-notice-review",
    ),
    path(
        "notices/<int:pk>/correct-identifier/",
        InternalIdentifierCorrectionView.as_view(),
        name="internal-notice-correct-identifier",
    ),
    path(
        "notices/<int:pk>/pages/<int:page_id>/secondary-ocr/",
        InternalSecondaryOCRPreviewView.as_view(),
        name="internal-notice-secondary-ocr",
    ),
]


from companies.collection_catalog import (
    InternalSourceCatalog,
    InternalCollectionSchedules,
)

urlpatterns += [
    path(
        "newspaper-sources/",
        InternalSourceCatalog.as_view(),
        name="internal-newspaper-sources",
    ),
    path(
        "collection-schedules/",
        InternalCollectionSchedules.as_view(),
        name="internal-collection-schedules",
    ),
]
