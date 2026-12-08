from django.urls import path

from . import views

urlpatterns = [
    path("register/start/", views.register_start),
    path("register/verify/", views.register_verify),
    path("register/complete/", views.register_complete),
    path("login/", views.login_view),
    path("logout/", views.logout_view),
    path("me/", views.me),
    path("subscribe/start/", views.subscribe_start),
    path("subscribe/verify/", views.subscribe_verify),
    path("unsubscribe/", views.unsubscribe),
    path("data/", views.user_data),
]