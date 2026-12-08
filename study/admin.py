from django.contrib import admin

from .models import StudySession


@admin.register(StudySession)
class StudySessionAdmin(admin.ModelAdmin):
    list_display = ("user", "subject", "started_on", "seconds", "free_trial", "ended_at")
    list_filter = ("free_trial", "started_on")
