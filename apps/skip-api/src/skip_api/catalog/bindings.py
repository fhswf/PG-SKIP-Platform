from copy import deepcopy
from typing import Any

from .models import (
    CapabilityRequirement,
    ResolvedCapability,
)


class CapabilityResolver:

    def resolve(
        self,
        requirements: dict[str, CapabilityRequirement],
        configuration: dict[str, Any],
    ) -> dict[str, ResolvedCapability]:

        result = {}

        for name, requirement in requirements.items():

            if requirement.when and not requirement.when.matches(configuration):
                continue

            parameters = deepcopy(requirement.parameters)

            for target, source in requirement.parameter_bindings.items():

                if source not in configuration:
                    raise ValueError(
                        f"Capability '{name}': "
                        f"missing configuration value '{source}'"
                    )

                parameters[target] = configuration[source]

            result[name] = ResolvedCapability(
                type=requirement.type,
                parameters=parameters,
            )

        return result
