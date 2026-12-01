from django.urls import path

from . import views

app_name = "aa_compression"

urlpatterns = [
    path("", views.index, name="index"),
    path("blueprints/search/", views.blueprint_search, name="blueprint_search"),
    path("plan/<int:pk>/", views.plan_detail, name="plan"),
    path("plan/<int:pk>/edit/", views.plan_edit, name="plan_edit"),
    path("plan/<int:pk>/recalculate/", views.plan_recalculate, name="plan_recalculate"),
    path("plan/<int:pk>/delete/", views.plan_delete, name="plan_delete"),
]
