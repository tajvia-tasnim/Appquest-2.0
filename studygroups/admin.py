from django.contrib import admin

from .models import GroupMember, Institution, StudyGroup, StudyProfile, GroupMessage


@admin.register(Institution)
class InstitutionAdmin(admin.ModelAdmin):
    list_display = ("name", "created_at")
    search_fields = ("name",)


@admin.register(StudyProfile)
class StudyProfileAdmin(admin.ModelAdmin):
    list_display = ("username", "user", "level", "icon_id")
    search_fields = ("username", "user__email")


@admin.register(StudyGroup)
class StudyGroupAdmin(admin.ModelAdmin):
    list_display = ("name", "institution", "category", "max_members", "owner", "created_at")
    list_filter = ("category", "level")
    search_fields = ("name", "institution__name")


@admin.register(GroupMember)
class GroupMemberAdmin(admin.ModelAdmin):
    list_display = ("group", "user", "role", "status", "pinned", "joined_at", "left_at")
    list_filter = ("status", "role")

@admin.register(GroupMessage)
class GroupMessageAdmin(admin.ModelAdmin):
    list_display = ("group", "user", "text", "created_at")
    search_fields = ("text", "user__email")
    list_filter = ("group",)