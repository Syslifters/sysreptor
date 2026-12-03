import re

from drf_spectacular.openapi import AutoSchema as SpectacularAutoSchema


class AutoSchema(SpectacularAutoSchema):
    def get_operation_id(self) -> str:
        try:
            view = self.view
        except (AssertionError, AttributeError):
            return super().get_operation_id()
        action = getattr(view, 'action', None)
        action_map = getattr(view, 'action_map', None) or {}
        if not action or sum(name == action for name in action_map.values()) > 1:
            return super().get_operation_id()

        tokens = [t.replace('-', '_') for t in self._tokenize_path()] or ['root']
        if re.search(r'<drf_format_suffix\w*:\w+>', self.path_regex):
            tokens.append('formatted')
        return '_'.join([*tokens, action])
