from django.urls import path
from . import views

app_name = "core"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("employee/<int:pk>/", views.employee_month, name="employee_month"),
    path("employee/<int:pk>/save/<str:date>/", views.save_day, name="save_day"),
    path("employee/<int:pk>/bulk/", views.bulk_fill, name="bulk_fill"),
    path("employee/<int:pk>/day/<str:date>/", views.day_view, name="day"),
    path("employee/<int:pk>/day/<str:date>/save-order/", views.save_order, name="save_order"),
    path("order/<int:item_id>/delete/", views.delete_order, name="delete_order"),
    path("config-fragment/", views.config_fragment, name="config_fragment"),
    path("add-tag/", views.add_tag, name="add_tag"),
    path("employee/<int:pk>/bulk-price/", views.bulk_price_fix, name="bulk_price_fix"),
    path("employee/<int:pk>/day/<str:date>/no-production/", views.toggle_no_production, name="no_production"),
    path("employee/<int:pk>/panel/<str:date>/", views.day_panel, name="day_panel"),
]