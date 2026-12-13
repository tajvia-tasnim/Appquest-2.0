from django.conf import settings
from django.db import models
from django.db.models.functions import Lower

LEVELS = [("School", "School"), ("College", "College"), ("University", "University"), ("Others", "Others")]
ICON_COUNT = 10   # icon_id is 0..9, matching the 10 icons


def make_key(text):
    """'  Dhaka   College ' -> 'dhaka college' (used to spot duplicate institution names)."""
    return " ".join((text or "").split()).lower()


class Institution(models.Model):
    """Every institution name a user has typed when creating a group. Powers the search box."""
    name = models.CharField(max_length=60)
    name_key = models.CharField(max_length=60, unique=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "institutions"
        ordering = ["name"]

    def save(self, *args, **kwargs):
        self.name = " ".join(self.name.split())
        self.name_key = make_key(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class StudyProfile(models.Model):
    """One per user: the name and icon other people see inside study groups."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="study_profile")
    username = models.CharField(max_length=20)
    level = models.CharField(max_length=20, choices=LEVELS, default="School")
    icon_id = models.PositiveSmallIntegerField(default=0)

    class Meta:
        db_table = "study_profiles"
        constraints = [
            # "Rahim" and "rahim" count as the same username.
            models.UniqueConstraint(Lower("username"), name="uniq_study_username_ci"),
            models.CheckConstraint(condition=models.Q(icon_id__lt=ICON_COUNT), name="study_icon_range"),
        ]

    def __str__(self):
        return self.username


class StudyGroup(models.Model):
    CATEGORIES = [("public", "Public"), ("private", "Private")]
    MAX_CHOICES = [(n, str(n)) for n in (10, 20, 30, 40, 50)]

    name = models.CharField(max_length=25)
    description = models.CharField(max_length=100, blank=True)
    institution = models.ForeignKey(Institution, on_delete=models.PROTECT, related_name="groups")
    level = models.CharField(max_length=20, choices=LEVELS, default="School")
    category = models.CharField(max_length=10, choices=CATEGORIES, default="public")
    needs_approval = models.BooleanField(default=False)
    max_members = models.PositiveSmallIntegerField(choices=MAX_CHOICES, default=10)
    password_hash = models.CharField(max_length=128, blank=True)   # only for private groups, hashed
    hour_goal = models.PositiveSmallIntegerField(default=0)        # hours per day, 0 = no goal
    pinned_message = models.CharField(max_length=300, blank=True)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="owned_groups")
    resources = models.JSONField(default=list, blank=True)         # uploaded PDFs list
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "study_groups"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(max_members__gte=10, max_members__lte=50),
                                   name="group_max_members_range"),
            models.CheckConstraint(condition=models.Q(hour_goal__lte=24), name="group_hour_goal_max24"),
            # Private groups are joined by name + password, so two private groups cannot share a name.
            models.UniqueConstraint(Lower("name"), condition=models.Q(category="private"),
                                    name="uniq_private_group_name_ci"),
        ]

    def __str__(self):
        return self.name


class GroupMember(models.Model):
    ROLES = [("owner", "Owner"), ("member", "Member")]
    STATUSES = [("pending", "Pending"), ("active", "Active"), ("left", "Left")]

    group = models.ForeignKey(StudyGroup, on_delete=models.CASCADE, related_name="members")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="group_memberships")
    role = models.CharField(max_length=10, choices=ROLES, default="member")
    status = models.CharField(max_length=10, choices=STATUSES, default="active")
    pinned = models.BooleanField(default=False)
    requested_at = models.DateTimeField(auto_now_add=True)
    joined_at = models.DateTimeField(null=True, blank=True)
    left_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "group_members"
        constraints = [
            # One row per user per group. Leaving and rejoining reuses the same row.
            models.UniqueConstraint(fields=["group", "user"], name="uniq_group_user"),
        ]
        indexes = [models.Index(fields=["user", "status"]), models.Index(fields=["group", "status"])]

    def __str__(self):
        return f"{self.user_id} in {self.group_id} ({self.status})"


class GroupMessage(models.Model):
    """One chat message. Saved forever, so a group never loses its chat history."""
    group = models.ForeignKey(StudyGroup, on_delete=models.CASCADE, related_name="messages")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="group_messages")
    text = models.CharField(max_length=300)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "group_messages"
        ordering = ["id"]
        indexes = [models.Index(fields=["group", "id"]),          # newest / older / new messages of one group
                   models.Index(fields=["user", "created_at"])]   # "how many did this user send today"

    def __str__(self):
        return f"{self.user_id} in {self.group_id}: {self.text[:30]}"