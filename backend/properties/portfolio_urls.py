from django.urls import path
from . import portfolio_api as api

app_name = "portfolio"
urlpatterns = [
    path("companies/", api.Companies.as_view(), name="companies"),
    path("properties/", api.Properties.as_view(), name="properties"),
    path("properties/<int:pk>/", api.PropertyDetail.as_view(), name="detail"),
    path("properties/<int:pk>/activate/", api.Monitoring.as_view(),
         {"action": "activate"}, name="activate"),
    path("properties/<int:pk>/pause/", api.Monitoring.as_view(),
         {"action": "pause"}, name="pause"),
    path("customer/properties/", api.CustomerProperties.as_view(), name="customer-list"),
    path("customer/properties/<int:pk>/", api.CustomerProperty.as_view(), name="customer-detail"),
]
