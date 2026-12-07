from functools import wraps
from pathlib import Path

from asgiref.sync import iscoroutinefunction
from django.http import HttpResponse, HttpResponseForbidden, HttpResponseNotFound
from django.middleware.csp import get_nonce
from django.utils.cache import add_never_cache_headers, patch_vary_headers
from django.views.decorators.http import require_safe


def inject_csp_nonce(html: str, nonce: str) -> str:
    return html.replace('<script', f'<script nonce="{nonce}"')


def require_same_origin_iframe(view_func):
    """
    Allow loading HTML pages only inside same-origin iframes
    """
    def is_allowed(request):
        dest = request.headers.get('Sec-Fetch-Dest')
        mode = request.headers.get('Sec-Fetch-Mode')
        site = request.headers.get('Sec-Fetch-Site')
        if not dest or not mode and not site:
            # Allow requests without Sec-Fetch-* headers: non HTTPS requests
            return True
        # Allow only same-origin iframe loading (block top-level navigation, cross origin, etc.)
        is_document = mode == 'navigate' or dest in {'document', 'iframe', 'frame', 'embed', 'object'}
        return not is_document or (dest == 'iframe' and site == 'same-origin')

    def add_vary(response):
        patch_vary_headers(response, ['Sec-Fetch-Dest', 'Sec-Fetch-Mode', 'Sec-Fetch-Site'])
        return response

    if iscoroutinefunction(view_func):
        @wraps(view_func)
        async def _wrapped_async_view(request, *args, **kwargs):
            response = await view_func(request, *args, **kwargs) if is_allowed(request) else HttpResponseForbidden()
            return add_vary(response)
        return _wrapped_async_view
    else:
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            response = view_func(request, *args, **kwargs) if is_allowed(request) else HttpResponseForbidden()
            return add_vary(response)
        return _wrapped_view


def is_html_file(path: str) -> bool:
    return path.endswith(('.html', '.htm'))


def get_static_file_plugin(path: str):
    from sysreptor.conf import plugins

    if not path.startswith('plugins/'):
        return None, None
    plugin_id, _, plugin_path = path.removeprefix('plugins/').partition('/')
    return next((p for p in plugins.enabled_plugins if p.plugin_id == plugin_id), None), plugin_path


def get_static_html_response(request, path: Path | str | None = None) -> HttpResponse:
    if path:
        html = Path(path).read_text()
    elif hasattr(request, 'static_file') and request.static_file is not None:
        # Plain (not pre-compressed) file without conditional/range request handling
        with request.static_file.get_response('GET', {}).file as f:
            html = f.read().decode()
    else:
        return HttpResponseNotFound()
    response = HttpResponse(inject_csp_nonce(html, str(get_nonce(request))), content_type='text/html; charset=utf-8')
    add_never_cache_headers(response)
    return response


@require_safe
def static_html_file(request, path: str):
    if not getattr(request, 'static_file', None) or not is_html_file(path):
        return HttpResponseNotFound()
    return _serve_static_html_file(request, path)


@require_same_origin_iframe
def _serve_static_html_file(request, path: str):
    plugin, plugin_path = get_static_file_plugin(path)
    if plugin_path is not None:
        if not plugin:
            # disabled or unknown plugin
            return HttpResponseNotFound()
        return plugin.get_static_html_response(request)
    else:
        return get_static_html_response(request)
