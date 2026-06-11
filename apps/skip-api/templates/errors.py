class TemplateError(Exception):
    pass


class TemplateNotFoundError(TemplateError):
    pass


class DuplicateTemplateError(TemplateError):
    pass


class InvalidTemplatePluginError(TemplateError):
    pass
