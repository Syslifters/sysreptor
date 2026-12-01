from datetime import timedelta
from urllib.parse import urlparse

from channels.security.websocket import OriginValidator, WebsocketDenier
from django.conf import settings
from django.core.exceptions import DisallowedHost
from django.http import HttpResponseNotFound
from django.middleware.csrf import CsrfViewMiddleware
from django.utils import cache, deprecation, timezone
from django.utils.http import parse_header_parameters
from whitenoise.middleware import WhiteNoiseMiddleware

from sysreptor.utils import license
from sysreptor.utils.static_files import get_static_file_plugin, is_html_file


class CustomCsrfMiddleware(CsrfViewMiddleware):
    def process_view(self, request, *args, **kwargs):
        # Skip CSRF checks for requests that cannot be sent cross-origin without a preflight request
        raw_content_type = request.META.get('CONTENT_TYPE', request.META.get('HTTP_CONTENT_TYPE', '')) or ''
        content_type, _ = parse_header_parameters(raw_content_type)
        if content_type not in ['application/x-www-form-urlencoded', 'multipart/form-data', 'text/plain', ''] or \
           request.method != 'POST':
            return None

        # Skip CSRF checks for same-origin browser requests where Origin matches Host.
        # Cross-site / sibling-origin form posts still require full CSRF validation.
        if self.check_origin_is_host(request):
            return None

        return super().process_view(request, *args, **kwargs)

    def check_origin_is_host(self, request):
        """
        Check if the Origin header is the same as the Host header.
        If they are equal, this means that the request was sent same-origin.
        """
        origin = request.META.get('HTTP_ORIGIN')
        if not origin:
            return False

        try:
            host = request.get_host()
        except DisallowedHost:
            return False

        # Check if Origin header is exacly the same as Host header.
        # Do not use django CSRF_TRUSTED_ORIGINS here
        allowed_origin = f"{'https' if request.is_secure() else 'http'}://{host}"
        return origin == allowed_origin

    def _origin_verified(self, request):
        if super()._origin_verified(request):
            return True

        try:
            parsed_origin = urlparse(request.META["HTTP_ORIGIN"])
        except ValueError:
            return False

        # Allow skipping origin checks
        return parsed_origin.scheme + '://*' in settings.CSRF_TRUSTED_ORIGINS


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

