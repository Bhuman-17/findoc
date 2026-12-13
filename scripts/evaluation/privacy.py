"""Explicit export gate for evaluation material. Offline is always the default."""


def require_export_authorization(authorized=False):
    if not authorized:
        raise PermissionError('Private-derived evaluation export is disabled. Obtain explicit user authorization before enabling --authorize-private-derived-export.')
