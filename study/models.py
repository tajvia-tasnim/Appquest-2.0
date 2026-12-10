from django.conf import settings
from django.db import models


class StudySession(models.Model):
    """One run of the timer. `seconds` is counted by the server from heartbeats, never by the browser."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="study_sessions")
    subject = models.CharField(max_length=60)
    started_at = models.DateTimeField()
    started_on = models.DateField()               # local (Asia/Dhaka) day the session started
    last_heartbeat = models.DateTimeField()
    ended_at = models.DateTimeField(null=True, blank=True)
    seconds = models.PositiveIntegerField(default=0)   # time actually counted
    counting = models.BooleanField(default=True)       # did the last heartbeat say "studying now"?
    free_trial = models.BooleanField(default=False)    # started while the user was not subscribed

    class Meta:
        indexes = [
            models.Index(fields=["user", "started_on"]),
            models.Index(fields=["user", "ended_at"]),
        ]

    def __str__(self):
        return f"{self.user_id} {self.subject} {self.seconds}s"
