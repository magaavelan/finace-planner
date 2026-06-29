from django.urls import path

from . import views


app_name = "portfolio"

urlpatterns = [
    path("", views.index, name="index"),
    path("generate-advice/", views.generate_advice_view, name="generate_advice"),
]
