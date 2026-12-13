"""The two kinds of registered account, and what each one can use.

    free     = registered, not subscribed   (users.is_subscribed is False)
    premium  = registered and subscribed    (users.is_subscribed is True)

Every account is in exactly one of the two. The column users.is_subscribed is the only thing that
decides it, and only the server changes it (after Applink confirms). This file is the ONE place
that lists what is premium, so no view has to guess.
"""

PREMIUM_FEATURES = {
    "sms_reminders",    # SMS before the application deadline of an Interested university
    "unlimited_timer",  # free accounts: 3 sessions of 10+ minutes, or 60 minutes in total
    "weekly_stats",     # study history and weekly chart (free accounts see today only)
    "study_groups",     # study groups, chat, cheers and resources
}


def can_use(user, feature):
    """True if this user may use the feature. Anything not listed above is free for every account."""
    if feature not in PREMIUM_FEATURES:
        return True
    return bool(getattr(user, "is_authenticated", False)) and user.is_subscribed