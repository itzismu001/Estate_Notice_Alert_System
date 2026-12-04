from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from config.cors import EnvironmentCorsMiddleware


@override_settings(
    CORS_ALLOWED_ORIGINS=["https://portal.example.test"],
    CORS_PREFLIGHT_MAX_AGE=600,
)
class EnvironmentCorsMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = EnvironmentCorsMiddleware(lambda request: HttpResponse("ok"))

    def test_allowed_origin_is_echoed_with_credentials(self):
        request = self.factory.get("/api/", HTTP_ORIGIN="https://portal.example.test")
        response = self.middleware(request)

        self.assertEqual(response["Access-Control-Allow-Origin"], "https://portal.example.test")
        self.assertEqual(response["Access-Control-Allow-Credentials"], "true")
        self.assertIn("Origin", response["Vary"])

    def test_valid_preflight_is_limited_to_allowlisted_origin_and_headers(self):
        request = self.factory.options(
            "/api/",
            HTTP_ORIGIN="https://portal.example.test",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,content-type,x-csrftoken",
        )
        response = self.middleware(request)

        self.assertEqual(response.status_code, 204)
        self.assertEqual(response["Access-Control-Allow-Origin"], "https://portal.example.test")
        self.assertEqual(response["Access-Control-Max-Age"], "600")

    def test_unknown_origin_and_unapproved_header_are_rejected(self):
        unknown_origin = self.factory.options(
            "/api/",
            HTTP_ORIGIN="https://attacker.example",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
        )
        disallowed_header = self.factory.options(
            "/api/",
            HTTP_ORIGIN="https://portal.example.test",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="x-forwarded-host",
        )

        self.assertEqual(self.middleware(unknown_origin).status_code, 403)
        self.assertEqual(self.middleware(disallowed_header).status_code, 403)
