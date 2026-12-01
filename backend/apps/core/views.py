from django.conf import settings
from django.http import HttpResponse


def spa_index(request):
    """Serve the built Svelte app."""
    index = settings.FRONTEND_DIST / "index.html"
    if not index.exists():
        return HttpResponse(
            "The frontend is not built. Run `npm run build` in frontend/.",
            status=404,
            content_type="text/plain",
        )
    return HttpResponse(index.read_text(encoding="utf-8"), content_type="text/html")
