from django.urls import path

from . import chat_views, dashboard_views, group_views, leaderboard_views, membership_views, views, cheer_views, resource_views


urlpatterns = [
    path("profile/", views.profile),
    path("profile/check/", views.username_check),
    path("create/", group_views.create_group),
    path("public/", group_views.public_groups),
    path("mine/", group_views.my_groups),
    path("institutions/", group_views.institution_suggest),
    path("join-private/", membership_views.join_private),
    path("<int:gid>/join/", membership_views.join_public),
    path("<int:gid>/requests/", membership_views.requests_view),
    path("<int:gid>/leave/", membership_views.leave),
    path("<int:gid>/pin/", membership_views.pin),
    path("<int:gid>/dashboard/", dashboard_views.dashboard),
    path("<int:gid>/goal/", dashboard_views.set_goal),
    path("<int:gid>/pinned/", dashboard_views.set_pinned),
    path("<int:gid>/leaderboard/", leaderboard_views.leaderboard),
    path("<int:gid>/chat/", chat_views.chat),
    path("<int:gid>/cheers/", cheer_views.cheers),
    path("<int:gid>/resources/", resource_views.resources),
    path("<int:gid>/resources/<str:rid>/", resource_views.download),
    path("<int:gid>/resources/<str:rid>/delete/", resource_views.remove),
]
