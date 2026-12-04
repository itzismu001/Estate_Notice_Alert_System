import os

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.urls import (
    get_resolver,
    URLPattern,
    URLResolver,
)

from rest_framework.settings import api_settings


def class_names(classes):

    return ", ".join(
        cls.__name__ for cls in classes
    ) or "None"


def inspect_routes(patterns, prefix=""):

    for pattern in patterns:

        route = prefix + str(pattern.pattern)

        if isinstance(pattern, URLResolver):

            yield from inspect_routes(
                pattern.url_patterns,
                route,
            )

        elif isinstance(pattern, URLPattern):

            if "api/" not in route:
                continue

            callback = pattern.callback

            view = (
                getattr(callback, "cls", None)
                or getattr(callback, "view_class", None)
            )

            if view is None:
                continue

            permissions = getattr(
                view,
                "permission_classes",
                api_settings.DEFAULT_PERMISSION_CLASSES,
            )

            authentication = getattr(
                view,
                "authentication_classes",
                api_settings.DEFAULT_AUTHENTICATION_CLASSES,
            )

            throttles = getattr(
                view,
                "throttle_classes",
                [],
            )

            yield (
                route,
                view.__name__,
                class_names(permissions),
                class_names(authentication),
                class_names(throttles),
            )


print("# Backend API Security Audit")
print()

print(
    "Global permissions:",
    class_names(
        api_settings.DEFAULT_PERMISSION_CLASSES
    ),
)

print()

for row in sorted(set(
    inspect_routes(
        get_resolver().url_patterns
    )
)):

    route, view, permissions, auth, throttles = row

    print("Route:", route)
    print("View:", view)
    print("Permissions:", permissions)
    print("Authentication:", auth)
    print("Throttling:", throttles)

    if permissions in ("AllowAny", "None"):
        print("REVIEW: Public access configuration")

    print("-" * 70)
