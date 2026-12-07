import logging
from datetime import timedelta
from urllib.parse import urlsplit

from channels.security.websocket import OriginValidator, WebsocketDenier
from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import HttpResponseNotFound
from django.middleware import csrf
from django.utils import cache, deprecation, timezone
from django.utils.http import parse_header_parameters
from django.utils.log import log_response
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
        if getattr(request, '_dont_enforce_csrf_checks', False):
            return None

        # Allow methods and content types that cannot be sent cross-origin without a CORS preflight request
        content_type, _ = parse_header_parameters(request.META.get('CONTENT_TYPE') or '')
        if request.method != 'POST' or content_type not in cls.SIMPLE_CONTENT_TYPES:
            return None

        # Sec-Fetch-Site is set by the browser and cannot be modified by JS. If present, it is authoritative,
        # even if Origin matches Host. Fall back to Origin for browsers that do not send Sec-Fetch-Site.
        sec_fetch_site = request.META.get('HTTP_SEC_FETCH_SITE')
        if sec_fetch_site is not None:
            is_same_origin = sec_fetch_site == 'same-origin'
        else:
            is_same_origin = cls._origin_matches_host(request)
        if is_same_origin:
            return None
        return cls.REASON_NOT_SAME_ORIGIN

    @staticmethod
    def _origin_matches_host(request):
        def normalize(url):
            parts = urlsplit(url)
            return parts.scheme, parts.hostname, parts.port or {'http': 80, 'https': 443}.get(parts.scheme)

        try:
            origin = normalize(request.META.get('HTTP_ORIGIN', ''))
            host = normalize(f'{request.scheme}://{request.get_host()}')
        except (ValueError, DisallowedHost):
            return False
        return origin[1] is not None and origin == host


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


class WebsocketOriginValidatorMiddleware(OriginValidator):
    def __init__(self, application):
        super().__init__(application, allowed_origins=settings.ALLOWED_HOSTS)

    async def __call__(self, scope, receive, send):
        if '*' in self.allowed_origins:
            if self.check_origin_is_host(scope):
                return await self.application(scope, receive, send)
            else:
                denier = WebsocketDenier()
                return await denier(scope, receive, send)

        return await super().__call__(scope, receive, send)

    def check_origin_is_host(self, scope):
        """
        Check if the origin header is the same as the host header.
        If they are equal, this means that the request was sent same-origin.

        Browsers always include the Origin header when establishing websocket connections via the WebSocket API
        (except from secure contexts, such as file:// URLs where the "Origin: null" is sent).
        Non-browser clients (e.g. CLI, API clients, etc.) may not send the Origin header.
        """
        host = self.get_header(scope, 'host')
        origin = self.get_header(scope, 'origin')
        allowed_origin = f"{'https' if scope.get('scheme') == 'wss' else 'http'}://{host}"

        return origin is None or origin == allowed_origin

    @staticmethod
    def get_header(scope, name):
        return next((header[1].decode() for header in scope.get('headers', []) if header[0] == name.encode()), None)

