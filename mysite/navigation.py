from django.utils.cache import patch_vary_headers


def vary_navigation(get_response):
    """Keep HTMX fragments separate from full documents in HTTP caches."""
    def middleware(request):
        response = get_response(request)
        if response.get("Content-Type", "").startswith("text/html"):
            patch_vary_headers(response, ["HX-Request", "HX-History-Restore-Request", "HX-Target"])
        return response

    return middleware
