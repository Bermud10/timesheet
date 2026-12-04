from django.urls import path
from . import views

app_name = "core"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("employee/<int:pk>/", views.employee_month, name="employee_month"),
    path("employee/<int:pk>/panel/<str:day>/", views.day_panel, name="day_panel"),
    path("employee/<int:pk>/save/<str:day>/", views.save_day, name="save_day"),
    path("employee/<int:pk>/save-order/<str:day>/", views.save_order, name="save_order"),
    path("employee/<int:pk>/bulk/", views.bulk_fill, name="bulk_fill"),
    path("employee/<int:pk>/bulk-price/", views.bulk_price_fix, name="bulk_price_fix"),
    path("employee/<int:pk>/day/<str:day>/", views.day_redirect, name="day"),
    path("employee/<int:pk>/day/<str:day>/no-production/", views.toggle_no_production, name="no_production"),
    path("employee/<int:pk>/order-modal/<str:day>/", views.order_modal, name="order_modal"),
    path("employee/<int:pk>/order-info/<str:day>/<str:order_number>/", views.order_info_modal, name="order_info_modal"),
    path("order/<int:item_id>/delete/", views.delete_order, name="delete_order"),
    path("order/<int:item_id>/restore/", views.restore_order, name="restore_order"),
    path("config-fragment/", views.config_fragment, name="config_fragment"),
    path("add-tag/", views.add_tag, name="add_tag"),
    path("search/", views.search, name="search"),
    path("employee/<int:pk>/misc-modal/<str:day>/", views.misc_modal, name="misc_modal"),
]