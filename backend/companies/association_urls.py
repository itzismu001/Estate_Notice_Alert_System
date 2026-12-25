from django.urls import path

from companies.association_api import ScheduleAssociationView

urlpatterns = [
    path(
        "notices/<int:pk>/schedule-associations/",
        ScheduleAssociationView.as_view(),
        name="internal-schedule-associations",
    ),
]
