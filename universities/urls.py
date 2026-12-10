from django.urls import path
from . import views

urlpatterns = [
    path("eligible/", views.eligible),
    path("circulars/<int:pk>/open/", views.circular_open),
    path("circulars/<int:pk>/download/", views.circular_download),
]