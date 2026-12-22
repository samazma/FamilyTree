"""Public link policy shared by the person editor and the exporter."""
import re
from urllib.parse import unquote, urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator


REFERENCE_FIELDS = ("wikipedia_url", "bio_url")
# One inherited reference has no verified HTTPS equivalent. Never downgrade other URLs.
LEGACY_BIO_562 = "http://www.albabtainpoeticprize.org/Encyclopedia/poet/1842.htm"
validate_http_url = URLValidator(schemes=["http", "https"])
# Parse the authority before looking at the query. An @ in ?ref=user@example.org
# must never make a malformed hostname look like a username.
_LINK_AUTHORITY = re.compile(
    r"(?:[^:@/?#]+(?::[^:@/?#]*)?@)?"
    r"(?P<host>\[[a-f0-9:.]+\]|[a-z0-9\u00a1-\uffff.-]+)(?::[0-9]{1,5})?",
    re.ASCII | re.IGNORECASE,
)
_LINK_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u206f\ufeff]")


def validate_public_link(value, field, row_id):
    """Keep validation in sync with the link helpers in app.js."""
    if value is None or value == "":
        return None
    try:
        if not isinstance(value, str) or re.search(r"[\s\\]|%(?![0-9a-fA-F]{2})", value):
            raise ValueError
        # Decode once for inspection only. Keep escaped separators and query data intact.
        if _LINK_CONTROL.search(unquote(value, errors="strict")):
            raise ValueError
        parts = urlsplit(value)
        authority = _LINK_AUTHORITY.fullmatch(parts.netloc)
        if not authority or re.search(r"[\u3002\uff0e\uff61]", authority["host"]):
            raise ValueError
        validate_http_url(f"{parts.scheme}://{parts.netloc}")
        _ = parts.port  # urllib rejects values outside 0..65535
        if field in REFERENCE_FIELDS:
            legacy = field == "bio_url" and row_id == 562 and value == LEGACY_BIO_562
            if not (parts.scheme == "https" or legacy) or parts.username is not None or len(value) > 500:
                raise ValueError
            host = parts.hostname.rstrip(".")
            if field == "wikipedia_url" and host != "wikipedia.org" and not host.endswith(".wikipedia.org"):
                raise ValueError
    except (ValidationError, ValueError):
        if field == "wikipedia_url":
            message = "أدخل رابط HTTPS صالحاً إلى ويكيبيديا."
        elif field == "bio_url":
            message = "أدخل رابط HTTPS صالحاً للسيرة أو المرجع."
        else:
            message = "رابط تواصل غير صالح."
        raise ValidationError(message) from None
    return value
