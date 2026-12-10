from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.db import models
from django.utils import timezone
from django.conf import settings


class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email is required")
        user = self.model(email=email.strip().lower(), **extra)
        user.set_password(password)  # PBKDF2-SHA256 hash, never stored in plain text
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    email = models.EmailField(unique=True)  # the login ID, stored lower-case
    name = models.CharField(max_length=60)
    phone = models.CharField(max_length=11, unique=True, null=True, blank=True)  # set when subscribing
    is_subscribed = models.BooleanField(default=False)
    applink_id = models.CharField(max_length=255, blank=True, default="")
    subscribed_at = models.DateTimeField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]

    def __str__(self):
        return f"{self.name} ({self.email})"

    @property
    def plan(self):
        """'premium' = registered and subscribed, 'free' = registered but not subscribed."""
        return "premium" if self.is_subscribed else "free"

    def as_dict(self):
        return {"name": self.name, "email": self.email, "phone": self.phone,
                "subscribed": self.is_subscribed, "plan": self.plan}


class PendingRegistration(models.Model):
    """A sign-up that has not finished yet (email code sent, not yet verified / password not set)."""
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=60)
    otp_hash = models.CharField(max_length=64, blank=True)
    otp_expires = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_sent = models.DateTimeField(null=True, blank=True)
    token_hash = models.CharField(max_length=64, blank=True, db_index=True)
    token_expires = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.email


class PendingSubscription(models.Model):
    """A subscription whose OTP Applink has texted but the user has not yet confirmed.
    Applink keeps the OTP itself; we only keep the reference number it gave us."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="pending_sub")
    phone = models.CharField(max_length=11)
    reference_no = models.CharField(max_length=100, blank=True, default="")
    otp_expires = models.DateTimeField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    last_sent = models.DateTimeField(null=True, blank=True)


class UserData(models.Model):
    """Everything script.js saves for an account (results, Interested list, subjects, sessions, filters)."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="saved")
    data = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "user_data"


class InterestedUnit(models.Model):
    """One row per user and university they pressed Interested on."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                             related_name="interests")
    university = models.ForeignKey("universities.University", on_delete=models.CASCADE,
                                   related_name="interested_users")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "interested_units"
        constraints = [
            models.UniqueConstraint(fields=["user", "university"], name="uniq_user_university_interest"),
        ]

    def __str__(self):
        return f"{self.user.email} -> {self.university.short_name}"



class UserResult(models.Model):
    """One current result per user. Saving again replaces it."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
                                related_name="result")
    group = models.CharField(max_length=20, blank=True, default="")   # science, commerce or arts
    ssc_gpa = models.DecimalField(max_digits=3, decimal_places=2)
    hsc_gpa = models.DecimalField(max_digits=3, decimal_places=2)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "user_results"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(ssc_gpa__gte=0, ssc_gpa__lte=5,
                                   hsc_gpa__gte=0, hsc_gpa__lte=5),
                name="gpa_between_0_and_5",
            ),
        ]

    def __str__(self):
        return f"{self.user.email}: SSC {self.ssc_gpa}, HSC {self.hsc_gpa}"


SUBJECT_CHOICES = [
    ("HIGHER_MATH", "Higher Math"),
    ("PHYSICS", "Physics"),
    ("CHEMISTRY", "Chemistry"),
    ("BIOLOGY", "Biology"),
    ("ENGLISH", "English"),
]


class UserSubjectMark(models.Model):
    """One row per subject the user filled in (0 to 5 rows), marks out of 200."""
    result = models.ForeignKey(UserResult, on_delete=models.CASCADE,
                               related_name="subject_marks")
    subject = models.CharField(max_length=20, choices=SUBJECT_CHOICES)
    marks = models.PositiveSmallIntegerField()

    class Meta:
        db_table = "user_subject_marks"
        constraints = [
            models.UniqueConstraint(fields=["result", "subject"],
                                    name="uniq_result_subject"),
            models.CheckConstraint(
                condition=models.Q(subject__in=["HIGHER_MATH", "PHYSICS", "CHEMISTRY",
                                                "BIOLOGY", "ENGLISH"]),
                name="subject_is_one_of_five",
            ),
            models.CheckConstraint(
                condition=models.Q(marks__gte=0, marks__lte=200),
                name="marks_between_0_and_200",
            ),
        ]

    def __str__(self):
        return f"{self.subject}: {self.marks}"


class ReminderLog(models.Model):
    """One row per SMS deadline reminder already sent, so the daily job never sends the same one twice."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reminders")
    unit_id = models.IntegerField()   # units.id (no foreign key: that table is created by the SQL files)
    deadline = models.DateField()
    days_before = models.PositiveSmallIntegerField()
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "reminder_log"
        constraints = [
            models.UniqueConstraint(fields=["user", "unit_id", "deadline", "days_before"],
                                    name="one_reminder_per_user_unit_and_day"),
        ]

    def __str__(self):
        return f"{self.user_id}: unit {self.unit_id}, {self.days_before} day(s) before {self.deadline}"