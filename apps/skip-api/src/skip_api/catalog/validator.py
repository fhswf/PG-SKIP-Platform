from jsonschema.validators import Draft7Validator

from .models import AppTemplate, ConfigurationError, ConfigurationResult


class ConfigurationValidator:

    def validate(self, template: AppTemplate, values: dict) -> ConfigurationResult:

        effective_values = {
            **template.defaults,
            **values,
        }

        validator = Draft7Validator(
            template.configuration_schema
        )

        errors = [
            ConfigurationError(
                path=list(error.absolute_path),
                message=error.message,
            )
            for error in validator.iter_errors(effective_values)
        ]

        return ConfigurationResult(
            valid=not errors,
            values=effective_values,
            errors=errors,
        )
