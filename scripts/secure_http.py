"""Prevent diagnostic credentials from being sent over unsafe URLs or redirects."""
import urllib.request
from urllib.parse import urlsplit


def validate_url(url):
    parsed = urlsplit(url)
    loopback = parsed.hostname in ('127.0.0.1', 'localhost', '::1')
    if not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError('Endpoint must have a hostname, without credentials or fragment')
    if parsed.scheme != 'https' and not (parsed.scheme == 'http' and loopback):
        raise ValueError('HTTPS is required except for loopback development')
    return parsed


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def open_request(request, timeout=30):
    validate_url(request.full_url if isinstance(request, urllib.request.Request) else request)
    return urllib.request.build_opener(NoRedirect()).open(request, timeout=timeout)
