from unittest.mock import MagicMock, patch

from capabilities import Claim
from capabilities.authentik import AuthentikCapability
from capabilities.authentik.operator import make_application_slug


def test_make_application_slug():
    slug = make_application_slug("team-data", "my-app")
    assert slug == "skip-app-team-data-my-app"
    assert len(slug) <= 50

    long_slug = make_application_slug("team-very-very-very-long-namespace-name", "super-duper-long-application-name")
    assert len(long_slug) <= 50
    assert long_slug.startswith("skip-app-")


def test_authentik_capability_provision_and_cleanup():
    mock_client = MagicMock()
    mock_client.get_flow_pk.side_effect = lambda s: f"flow-{s}"
    mock_client.get_certificate_pk.return_value = "cert-pk-123"
    mock_client.get_scope_mapping_pk.side_effect = lambda s: f"scope-{s}"
    mock_client.get_or_create_roles_scope_mapping.return_value = "scope-roles-pk"
    mock_client.get_provider_by_name.return_value = None
    mock_client.create_provider.return_value = {"pk": 42}
    mock_client.get_application.return_value = None
    mock_client.create_application.return_value = {"pk": "app-uuid-1"}
    mock_client.get_group_by_name.side_effect = lambda name: {"pk": f"grp-{name}"}
    mock_client.list_entitlements.return_value = []
    mock_client.create_entitlement.side_effect = lambda app, name: {"name": name, "pbm_uuid": f"ent-{name}"}

    claim = Claim(
        name="my-demo-auth",
        namespace="team-data",
        uid="uid-1234",
        api_version="platform.skip.io/v1alpha1",
        kind="CapabilityClaim",
        spec={
            "type": "identity",
            "properties": {
                "app_name": "my-demo",
                "roles": ["developer", "user", "viewer"],
                "app_url": "http://my-demo.team-data.apps.localhost:8080",
            },
        },
    )

    cap = AuthentikCapability(
        authentik=mock_client,
        issuer_base_url="http://auth.apps.localhost:8080/application/o/",
    )

    with patch("capabilities.authentik.operator.ensure_secret") as mock_ensure_secret, \
         patch("capabilities.authentik.operator.read_secret_dict", return_value={}):
        binding = cap.provision(claim)

        assert binding.endpoint == "http://auth.apps.localhost:8080/application/o/skip-app-team-data-my-demo/"
        assert binding.secret_ref.name == "my-demo-auth-credentials"
        assert binding.secret_ref.key == "client-secret"

        mock_client.create_provider.assert_called_once()
        mock_client.create_application.assert_called_once()
        # Entitlements for 3 roles
        assert mock_client.create_entitlement.call_count == 3
        mock_ensure_secret.assert_called_once()
        secret_data = mock_ensure_secret.call_args[1]["data"]
        assert "client-id" in secret_data
        assert "client-secret" in secret_data
        assert secret_data["roles"] == "developer,user,viewer"
        assert secret_data["issuer"] == binding.endpoint

    # Test cleanup
    mock_client.get_application.return_value = {"pk": "app-uuid-1"}
    mock_client.get_provider_by_name.return_value = {"pk": 42}
    cap.cleanup(claim)
    mock_client.delete_application.assert_called_once_with("skip-app-team-data-my-demo")
    mock_client.delete_provider.assert_called_once_with(42)
