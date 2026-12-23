import pytest
from pydantic import ValidationError

from skip_platform.capabilities.models import CapabilityClaimSpec, ReconcileResult


def test_claim_spec_defaults():
    spec = CapabilityClaimSpec.model_validate({"capability": "postgresql"})

    assert spec.parameters == {}


def test_claim_spec_requires_capability():
    with pytest.raises(ValidationError):
        CapabilityClaimSpec.model_validate({"parameters": {}})


def test_reconcile_result_defaults():
    result = ReconcileResult(ready=False)

    assert result.reason is None
    assert result.outputs == {}
