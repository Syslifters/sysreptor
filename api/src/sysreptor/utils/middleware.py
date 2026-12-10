import logging
from datetime import timedelta
from urllib.parse import urlsplit

from channels.security.websocket import WebsocketDenier
from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.core.handlers.asgi import ASGIRequest
from django.http import HttpResponseNotFound
from django.middleware import csrf
from django.utils import cache, deprecation, timezone
from django.utils.http import parse_header_parameters
from django.utils.log import log_response
from rest_framework.permissions import SAFE_METHODS
from whitenoise.middleware import WhiteNoiseMiddleware

from sysreptor.utils import license
from sysreptor.utils.static_files import get_static_file_plugin, is_html_file


class CsrfMiddleware(deprecation.MiddlewareMixin):
    """
    CSRF protection based on the Sec-Fetch-Site and Origin headers. CSRF tokens are not used.
    Replaces django.middleware.csrf.CsrfViewMiddleware.
    DRF views are csrf_exempt; sysreptor.users.auth.SessionAuthentication calls check_request() for them.
    """

    REASON_NOT_SAME_ORIGIN = 'Origin checking failed - request is not same-origin.'
    # Content types that browsers send cross-origin without a CORS preflight request
    SIMPLE_CONTENT_TYPES = frozenset({'application/x-www-form-urlencoded', 'multipart/form-data', 'text/plain', ''})
    logger = logging.getLogger('django.security.csrf')

    def process_view(self, request, callback, callback_args, callback_kwargs):
        if getattr(callback, 'csrf_exempt', False):
            return None

        reason = self.check_request(request)
        if not reason:
            return None
        response = csrf._get_failure_view()(request, reason=reason)
        log_response('Forbidden (%s): %s', reason, request.path, response=response, request=request, logger=self.logger)
        return response

    @classmethod
    def check_request(cls, request):
        """
        Return None if the request is allowed, otherwise the reason for rejecting it.
        """
        if getattr(request, '_dont_enforce_csrf_checks', False) or request.method in SAFE_METHODS:
            return None

        # Browsers send Sec-Fetch-Site: check all unsafe requests, regardless of method and content type.
        # Without Sec-Fetch-Site (non-browser clients, old browsers): allow methods and content types
        # that cannot be sent cross-origin without a CORS preflight request.
        sec_fetch_site = request.META.get('HTTP_SEC_FETCH_SITE')
        if sec_fetch_site is None:
            content_type, _ = parse_header_parameters(request.META.get('CONTENT_TYPE') or '')
            if request.method != 'POST' or content_type not in cls.SIMPLE_CONTENT_TYPES:
                return None

        try:
            host = request.get_host()
        except DisallowedHost:
            host = None
        if cls.is_same_origin(
            sec_fetch_site=sec_fetch_site,
            origin=request.META.get('HTTP_ORIGIN'),
            scheme=request.scheme,
            host=host,
        ):
            return None
        return cls.REASON_NOT_SAME_ORIGIN

    @classmethod
    def is_same_origin(cls, sec_fetch_site, origin, scheme, host):
        """
        Check if a request was sent same-origin.
        sec_fetch_site and origin are the request headers (None if missing).
        scheme and host are of the request URL (host is None if it is not in ALLOWED_HOSTS).
        """
        # Sec-Fetch-Site is set by the browser and cannot be modified by JS. If present, it is authoritative,
        # even if Origin matches Host. Fall back to Origin for browsers that do not send Sec-Fetch-Site.
        if sec_fetch_site is not None:
            return sec_fetch_site == 'same-origin'
        if not origin or not host:
            return False
        try:
            origin = cls._normalize_origin(origin)
            expected = cls._normalize_origin(f'{scheme}://{host}')
        except ValueError:
            return False
        return origin[1] is not None and origin == expected

    @staticmethod
    def _normalize_origin(url):
        parts = urlsplit(url)
        scheme = {'ws': 'http', 'wss': 'https'}.get(parts.scheme, parts.scheme)
        return scheme, parts.hostname, parts.port or {'http': 80, 'https': 443}.get(scheme)


class ExtendSessionMiddleware(deprecation.MiddlewareMixin):
    def process_request(self, request):
        if request.session and request.session.session_key and \
            request.session.expire_date - timezone.now() < timedelta(seconds=request.session.get_expiry_age() / 2):
            # Extend session lifetime
            # When a session value is changed the session is updated in the DB and its lifetime is reset to SESSION_COOKIE_AGE
            # This does not affect the "Expire" attribute on the session cookie.
            # If SESSION_EXPIRE_AT_BROWSER_CLOSE=True, the Expire attribute is still unset
            request.session['tmp_extend_session_time'] = request.session.get('tmp_extend_session_time', 0) + 1


class AdminSessionMiddleware(deprecation.MiddlewareMixin):
    def process_request(self, request):
        if request.user and request.user.is_superuser:
            if request.session and request.session.get('admin_permissions_enabled'):
                request.user.admin_permissions_enabled = True
            elif not license.is_professional():
                # All users in community edition have admin permissions
                request.user.admin_permissions_enabled = True


class CacheControlMiddleware(deprecation.MiddlewareMixin):
    def process_response(self, request, response):
        # Do not cache API responses and django views
        # Cache headers of static files are set by StaticFilesMiddleware
        if not response.has_header('Cache-Control'):
            cache.add_never_cache_headers(response)
        return response


class PermissionsPolicyMiddleware(deprecation.MiddlewareMixin):
    def __init__(self, get_response):
        super().__init__(get_response)
        # Settings do not change at runtime: build the header value once
        self.permissions_policy = ', '.join(f"{k}={v or '()'}" for k, v in settings.PERMISSIONS_POLICY.items())

    def process_response(self, request, response):
        response.headers.setdefault('Permissions-Policy', self.permissions_policy)
        return response


class StaticFilesMiddleware(WhiteNoiseMiddleware):
    """
    Serve static files (core and plugins) via whitenoise.
    """

    def __call__(self, request):
        if self.autorefresh:
            static_file = self.find_file(request.path_info)
        else:
            static_file = self.files.get(request.path_info)
        if static_file is None:
            return self.get_response(request)

        path = request.path_info[len(self.static_prefix):]
        plugin, plugin_path = get_static_file_plugin(path)
        if plugin_path is not None and not plugin:
            # files of disabled or unknown plugin
            return HttpResponseNotFound()

        if is_html_file(path):
            request.static_file = static_file
            return self.get_response(request)
        else:
            return self.serve(static_file, request)

    def add_mime_headers(self, headers, path, url):
        super().add_mime_headers(headers, path, url)
        if settings.SECURE_CONTENT_TYPE_NOSNIFF:
            headers['X-Content-Type-Options'] = 'nosniff'


class WebsocketCsrfMiddleware:
    """
    CSRF protection for WebSocket connections (cross-site WebSocket hijacking).
    Uses the same same-origin checks as CsrfMiddleware.
    Browsers always send the Origin header in WebSocket handshakes. Connections without Origin and
    Sec-Fetch-Site come from non-browser clients and are allowed.
    """

    def __init__(self, application):
        self.application = application

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'websocket' and not self.check_scope(scope):
            return await WebsocketDenier()(scope, receive, send)
        return await self.application(scope, receive, send)

    @staticmethod
    def check_scope(scope):
        request = ASGIRequest({'method': scope.get('method', 'GET')} | scope, None)
        try:
            host = request.get_host()
        except DisallowedHost:
            return False

        sec_fetch_site = request.META.get('HTTP_SEC_FETCH_SITE')
        origin = request.META.get('HTTP_ORIGIN')
        if sec_fetch_site is None and origin is None:
            return True

        scheme = request.scheme
        if (
            settings.SECURE_PROXY_SSL_HEADER and
            (header_value := request.META.get(settings.SECURE_PROXY_SSL_HEADER[0])) and
            header_value.split(',', 1)[0].strip().lower() in {'https', 'wss'}
        ):
            # Normalize scheme: wss to https
            scheme = 'https'

        return CsrfMiddleware.is_same_origin(
            sec_fetch_site=sec_fetch_site,
            origin=origin,
            scheme=scheme,
            host=host,
        )
