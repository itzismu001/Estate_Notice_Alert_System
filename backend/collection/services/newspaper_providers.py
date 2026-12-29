"""Server-configured collection providers. No URLs supplied by API clients."""
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
import re
from urllib.parse import urlsplit

from django.conf import settings

LEGACY_PROVIDER = "INDUPAPER"
AUTHORIZED_PDF_PROVIDER = "AUTHORIZED_PDF"
LEGACY_SOURCE_NAME = "Hindustan Times Delhi"
SUPPORTED_PROVIDERS = frozenset({LEGACY_PROVIDER, AUTHORIZED_PDF_PROVIDER})


class ProviderConfigurationError(ValueError):
    """No usable, approved provider configuration for this edition."""


@dataclass(frozen=True)
class NewspaperProvider:
    name: str
    provider: str
    url_template: str | None = None
    educational: bool = False

    def edition_url(self, publication_date):
        if self.provider != AUTHORIZED_PDF_PROVIDER or not self.url_template:
            raise ProviderConfigurationError("No authorized PDF feed configured.")
        if type(publication_date) is not date:
            raise ProviderConfigurationError("Publication date must be a date.")
        return self.url_template.replace("{date}", publication_date.isoformat())


def _validated_template(template):
    # Only static, administrator-configured HTTPS origins; exactly one date in
    # the path. No query strings, userinfo, ports other than 443 or redirects.
    if not isinstance(template, str) or template.count("{date}") != 1:
        raise ProviderConfigurationError("PDF feed must include one {date} placeholder.")
    if len(template) > 1000 or not template.isascii() or any(
        ch.isspace() or ord(ch) < 32 or ch == "\\" for ch in template
    ):
        raise ProviderConfigurationError("Invalid PDF feed URL.")
    try:
        parsed = urlsplit(template)
        host = parsed.hostname or ""
        port = parsed.port
    except ValueError as error:
        raise ProviderConfigurationError("Invalid PDF feed URL.") from error
    if (
        parsed.scheme != "https"
        or not host
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.query
        or parsed.fragment
        or "?" in template
        or "#" in template
        or "{date}" not in parsed.path
        or "{" in template.replace("{date}", "")
        or "}" in template.replace("{date}", "")
        or not re.fullmatch(
            r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",
            host,
        )
        or host.endswith((".localhost", ".local", ".internal", ".test"))
        or "%" in parsed.path
        or any(part in (".", "..") for part in parsed.path.split("/"))
        or not parsed.path.lower().endswith(".pdf")
    ):
        raise ProviderConfigurationError("PDF feed must use an approved HTTPS publisher domain and dated PDF path.")
    return template


def resolve_newspaper_provider(source_name):
    """Resolve an exact registered edition using deployment configuration.

    The old provider remains compatible for existing requests and tests.
    New sources are not eligible until explicitly configured and approved.
    """
    if source_name == LEGACY_SOURCE_NAME:
        return NewspaperProvider(source_name, LEGACY_PROVIDER)

    from collection.services.educational_indupaper import EDITIONS, require_educational_environment

    if isinstance(source_name, str) and source_name in EDITIONS:
        try:
            require_educational_environment()
        except ValueError as error:
            raise ProviderConfigurationError(str(error)) from error
        return NewspaperProvider(source_name, LEGACY_PROVIDER, educational=True)

    feeds = getattr(settings, "AUTHORIZED_NEWSPAPER_PDF_FEEDS", {})
    if not isinstance(feeds, Mapping):
        raise ProviderConfigurationError("Invalid authorized newspaper feed configuration.")
    if not isinstance(source_name, str) or source_name not in feeds:
        raise ProviderConfigurationError("Newspaper is not configured for scheduled collection.")
    entry = feeds[source_name]
    if (
        not isinstance(entry, Mapping)
        or entry.get("approved") is not True
        or not isinstance(entry.get("authorization_reference"), str)
        or not entry["authorization_reference"].strip()
    ):
        raise ProviderConfigurationError("Newspaper feed has not been approved.")
    return NewspaperProvider(
        source_name, AUTHORIZED_PDF_PROVIDER,
        _validated_template(entry.get("url_template")),
    )
