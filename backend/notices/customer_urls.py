from django.urls import path

from notices.customer_api import (
    CustomerNoticeSearchView,
    CustomerNoticeDetailView,
)


urlpatterns = [
    path(
        "customer/notices/search/",
        CustomerNoticeSearchView.as_view(),
        name="customer-notice-search",
    ),
    path(
        "customer/notices/<int:notice_id>/",
        CustomerNoticeDetailView.as_view(),
        name="customer-notice-detail",
    ),
]
