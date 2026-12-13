from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, Http404
from django.urls import include, path
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET


def _serve(name, content_type):
    f = settings.FRONTEND_DIR / name
    if not f.is_file():
        raise Http404
    response = FileResponse(open(f, "rb"), content_type=content_type)
    response["Cache-Control"] = "no-cache"  # always check for a newer file, so edits show up on a normal refresh
    return response


@require_GET
@ensure_csrf_cookie  # sets the csrftoken cookie that script.js sends back on every POST
def index(request):
    return _serve("index.html", "text/html; charset=utf-8")


@require_GET
def style(request):
    return _serve("style.css", "text/css; charset=utf-8")


@require_GET
def script(request):
    return _serve("script.js", "text/javascript; charset=utf-8")


@require_GET
def scholarships(request):
    return _serve("scholarships.js", "text/javascript; charset=utf-8")


urlpatterns = [
    path("", index),
    path("style.css", style),
    path("script.js", script),
    path("scholarships.js", scholarships),
     path("api/study/", include("study.urls")),
    path("api/groups/", include("studygroups.urls")),
    path("api/auth/", include("accounts.urls")),
    path("api/", include("universities.urls")),
    path("admin/", admin.site.urls),
    path("api/results/", include("studygroups.results_urls")),
]
