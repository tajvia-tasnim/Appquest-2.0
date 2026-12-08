from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import (PendingRegistration, PendingSubscription, User, UserData,
                     InterestedUnit, UserResult, UserSubjectMark, ReminderLog)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("email", "name", "phone", "is_subscribed", "date_joined", "is_staff")
    list_filter = ("is_subscribed", "is_staff", "is_active")
    search_fields = ("email", "name", "phone")
    ordering = ("-date_joined",)
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("name", "phone", "is_subscribed", "subscribed_at")}),
        ("Permissions", {"fields": ("is_active", "is_staff", "is_superuser", "groups", "user_permissions")}),
        ("Dates", {"fields": ("last_login", "date_joined")}),
    )
    add_fieldsets = (
        (None, {"classes": ("wide",), "fields": ("email", "name", "password1", "password2")}),
    )


@admin.register(PendingRegistration)
class PendingAdmin(admin.ModelAdmin):
    list_display = ("email", "attempts", "last_sent", "created_at")
    readonly_fields = ("otp_hash", "token_hash")

@admin.register(PendingSubscription)
class PendingSubAdmin(admin.ModelAdmin):
    list_display = ("user", "phone", "attempts", "last_sent")
    readonly_fields = ("reference_no",)

@admin.register(UserData)
class UserDataAdmin(admin.ModelAdmin):
    list_display = ("user", "updated_at")
    search_fields = ("user__email",)

@admin.register(InterestedUnit)
class InterestedUnitAdmin(admin.ModelAdmin):
    list_display = ("user", "university", "created_at")

@admin.register(UserResult)
class UserResultAdmin(admin.ModelAdmin):
        list_display = ("user", "group", "ssc_gpa", "hsc_gpa", "updated_at")

@admin.register(UserSubjectMark)
class UserSubjectMarkAdmin(admin.ModelAdmin):
    list_display = ("result", "subject", "marks")
    list_filter = ("subject",)


@admin.register(ReminderLog)
class ReminderLogAdmin(admin.ModelAdmin):
    list_display = ("user", "unit_id", "deadline", "days_before", "sent_at")
    list_filter = ("days_before",)