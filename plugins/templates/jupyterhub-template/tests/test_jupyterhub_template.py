from jupyterhub_template import JupyterHubConfig, JupyterHubTemplate


def test_build_standard_kmu_spec():
    template = JupyterHubTemplate()
    config = JupyterHubConfig(
        app_name="jupyterhub-demo",
        display_name="Demo JupyterHub",
        business_use_case="machine-learning",
        package_bundle="machine-learning-classic",
        extra_pip_packages="plotly,openpyxl",
    )

    spec = template.build(config)

    assert len(spec.components) == 1
    assert spec.components[0].name == "jupyterhub-demo"
    assert spec.components[0].port == 8888
    assert "scikit-learn" in spec.components[0].packages
    assert "plotly" in spec.components[0].packages

    capabilities = {cap.type: cap.config for cap in spec.capabilities}
    assert capabilities["jupyterhub"]["display_name"] == "Demo JupyterHub"
    assert capabilities["persistent-storage"]["scope"] == "per-user"
    assert capabilities["notebook-template-library"]["business_use_case"] == "machine-learning"
    assert capabilities["ingress"]["path"] == "/apps/jupyterhub-demo"


def test_profile_list_contains_default_profile():
    config = JupyterHubConfig(default_user_profile="power-users")
    profiles = config.selected_profile_list()

    assert any(p["slug"] == "power-users" and p["default"] for p in profiles)
    assert any(p["slug"] == "standard-kmu" for p in profiles)


def test_recommended_template_bundle_for_procurement():
    config = JupyterHubConfig(business_use_case="procurement-inventory")
    templates = config.selected_notebook_templates()
    template_ids = {template["id"] for template in templates}

    assert "blank-notebook" in template_ids
    assert "inventory-optimization" in template_ids


def test_config_rejects_invalid_app_name():
    try:
        JupyterHubConfig(app_name="Invalid_Name")
    except ValueError as exc:
        assert "app_name" in str(exc)
    else:
        raise AssertionError("invalid app_name was accepted")


def test_custom_image_required_when_selected():
    try:
        JupyterHubConfig(runtime_image="custom")
    except ValueError as exc:
        assert "custom_runtime_image" in str(exc)
    else:
        raise AssertionError("custom image without image reference was accepted")
