from functools import wraps

from django.core.cache import cache

from .api import err


def count(key, window):
    """Add 1 to a counter that starts over `window` seconds after its first use. Returns the new total."""
    cache.add(key, 0, window)
    try:
        return cache.incr(key)
    except ValueError:               # it expired a moment ago: start again
        cache.set(key, 1, window)
        return 1


def hit(key, limit, window):
    """True while the number of uses in this window is still within the limit."""
    return count(key, window) <= limit


def throttle(name, limit, window):
    """View decorator: at most `limit` calls per `window` seconds per logged-in user.
    Put it BELOW @require_GET / @require_POST."""
    def deco(view):
        @wraps(view)
        def inner(request, *args, **kwargs):
            if request.user.is_authenticated and not hit(f"rl:{name}:{request.user.pk}", limit, window):
                return err("Too many requests. Please slow down.", 429, "rate_limited")
            return view(request, *args, **kwargs)
        return inner
    return deco