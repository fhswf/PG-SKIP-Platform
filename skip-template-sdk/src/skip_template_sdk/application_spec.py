from dataclasses import field

from pydantic.dataclasses import dataclass

from skip_template_sdk.components import Component


@dataclass
class CapabilityRequest:
    """
    Capabilities request describing what type of capability is requested
    from the platform (i.e. LLM-Provider, S3 Storage )
    """

    type: str
    config: dict


@dataclass
class ApplicationSpec:
    """
    An application specification is a collection of both components and
    capabilities. Components are dedicated units of deployment while
    while capabilities define provided services by the platform. Examples
    might be shared LLM providers or storage services like s3.
    """

    components: list[Component] = field(default_factory=list)
    capabilities: list[CapabilityRequest] = field(default_factory=list)
