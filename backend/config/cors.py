from django.conf import settings
from django.http import HttpResponse
from django.utils.cache import patch_vary_headers


class EnvironmentCorsMiddleware:
    """Credentialed CORS for exact origins from CORS_ALLOWED_ORIGINS."""

    allowed_methods = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})
    allowed_headers = frozenset({
        "authorization",
        "content-type",
        "x-csrftoken",
        "x-requested-with",
    })

    def __init__(self, get_response):
        self.get_response = get_response
        self.allowed_origins = frozenset(settings.CORS_ALLOWED_ORIGINS)

    def __call__(self, request):
        origin = request.headers.get("Origin", "")
        if request.method == "OPTIONS" and request.headers.get(
            "Access-Control-Request-Method",
        ):
            response = self._preflight(request, origin)
        else:
            response = self.get_response(request)

        if origin and origin in self.allowed_origins:
            response["Access-Control-Allow-Origin"] = origin
            response["Access-Control-Allow-Credentials"] = "true"
            patch_vary_headers(response, ["Origin"])
        return response

    def _preflight(self, request, origin):
        if not origin or origin not in self.allowed_origins:
            return HttpResponse(status=403)

        requested_method = request.headers.get(
            "Access-Control-Request-Method", "",
        ).upper()
        requested_headers = {
            item.strip().lower()
            for item in request.headers.get(
                "Access-Control-Request-Headers", "",
            ).split(",")
            if item.strip()
        }
        if (
            requested_method not in self.allowed_methods
            or not requested_headers.issubset(self.allowed_headers)
        ):
            return HttpResponse(status=403)

        response = HttpResponse(status=204)
        response["Access-Control-Allow-Methods"] = ", ".join(
            sorted(self.allowed_methods)
        )
        response["Access-Control-Allow-Headers"] = ", ".join(
            sorted(self.allowed_headers)
        )
        response["Access-Control-Max-Age"] = str(
            settings.CORS_PREFLIGHT_MAX_AGE
        )
        patch_vary_headers(response, ["Origin", "Access-Control-Request-Method", "Access-Control-Request-Headers"])
        return response
