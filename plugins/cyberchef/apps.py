from django.utils.csp import CSP
from django.utils.decorators import method_decorator
from django.views.decorators.csp import csp_override

from sysreptor.plugins import PluginConfig


class CyberChefPluginConfig(PluginConfig):
    """
    Add CyberChef to SysReptor.
    """

    plugin_id = '55da13c0-85c5-498a-998f-700711efbee0'

    @method_decorator(csp_override({
        'default-src': [CSP.NONE],
        'base-uri': [CSP.NONE],
        'object-src': [CSP.NONE],
        'script-src': [CSP.SELF, CSP.NONCE, CSP.WASM_UNSAFE_EVAL],
        'style-src': [CSP.SELF, CSP.UNSAFE_INLINE],
        'img-src': [CSP.SELF, 'data:', 'blob:'],
        'font-src': [CSP.SELF],
        'worker-src': [CSP.SELF, 'blob:'],
        'connect-src': [CSP.NONE],
        'frame-src': [CSP.NONE],
        'form-action': [CSP.NONE],
        'frame-ancestors': [CSP.SELF],
    }))
    def get_static_html_response(self, request):
        return super().get_static_html_response(request)
