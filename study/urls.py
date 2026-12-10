from django.urls import path

from . import views

urlpatterns = [
    path("status/", views.status),
    path("start/", views.start),
    path("heartbeat/", views.heartbeat),
    path("stop/", views.stop),
    path("summary/", views.summary),
    path("history/", views.history),
]
