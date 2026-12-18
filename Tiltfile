# Eigene Dienste (deploy/layers/control-plane) mit Hot-Reload im lokalen Cluster.
# Infrastruktur- und Plattform-Layer installiert vorher `make setup-local`.

CLUSTER_CONTEXT = 'k3d-skip-local'
if k8s_context() != CLUSTER_CONTEXT:
    fail('Falscher kube-context %r, erwartet %r (make setup-local)' % (k8s_context(), CLUSTER_CONTEXT))

NAMESPACE = 'control-plane'
# Platzhalter-Registry; Tilt ersetzt die Image-Referenzen durch die k3d-Registry.
IMAGE_REGISTRY = 'skip-dev'


# --- Images (Dockerfile.dev, Live-Update statt Rebuild) ---------------------

# uv-Workspace: beide Python-Images brauchen alle Workspace-Mitglieder.
PYTHON_CONTEXT = ['pyproject.toml', 'uv.lock', 'services/skip-api', 'services/capability-operator',
                  'packages', 'plugins']
PYTHON_DEPS_FILES = ['pyproject.toml', 'uv.lock', 'services/skip-api/pyproject.toml',
                     'services/capability-operator/pyproject.toml',
                     'packages/skip-capability-sdk/pyproject.toml',
                     'plugins/capabilities/litellm/pyproject.toml',
                     'plugins/capabilities/qdrant/pyproject.toml']
PYTHON_LIVE_UPDATE = [
    # Neue Abhaengigkeiten: Image neu bauen (uv sync)
    fall_back_on(PYTHON_DEPS_FILES),
    # Workspace ist editable installiert; uvicorn bzw. watchfiles laden neu.
    sync('services/skip-api', '/app/services/skip-api'),
    sync('services/capability-operator', '/app/services/capability-operator'),
    sync('packages', '/app/packages'),
    sync('plugins', '/app/plugins'),
]

# skip-api liest den Template-Katalog aus /app/templates (templateSources in
# deploy/layers/control-plane/skip-api/values.yaml); lokale Aenderungen werden nach /app/templates synchronisiert.
docker_build(
    '%s/skip-api' % IMAGE_REGISTRY,
    '.',
    dockerfile='services/skip-api/Dockerfile.dev',
    only=PYTHON_CONTEXT + ['templates'],
    live_update=PYTHON_LIVE_UPDATE + [sync('templates', '/app/templates')],
)

docker_build(
    '%s/capability-operator' % IMAGE_REGISTRY,
    '.',
    dockerfile='services/capability-operator/Dockerfile.dev',
    only=PYTHON_CONTEXT,
    live_update=PYTHON_LIVE_UPDATE,
)

docker_build(
    '%s/skip-web' % IMAGE_REGISTRY,
    'services/skip-web',
    dockerfile='services/skip-web/Dockerfile.dev',
    live_update=[
        # Abhaengigkeiten und Vite-/SvelteKit-Konfiguration: Image neu bauen
        fall_back_on(['services/skip-web/package.json', 'services/skip-web/package-lock.json',
                      'services/skip-web/vite.config.ts', 'services/skip-web/svelte.config.js']),
        # Vite-Dev-Server mit HMR
        sync('services/skip-web/src', '/app/src'),
        sync('services/skip-web/static', '/app/static'),
    ],
)


# --- Dienste (skip-api, skip-web, capability-operator) ----------------------

LAYER = 'deploy/layers/control-plane'
ENVIRONMENT_VALUES = 'deploy/environments/local.yaml'
CLUSTER_SCOPED = ['Namespace', 'CustomResourceDefinition', 'ClusterRole', 'ClusterRoleBinding']


def service(name, workload='', ingress=False, **kwargs):
    """Rendert einen Dienst wie Argo CD: Chart, manifests/ und optional Ingress."""
    values = ['%s/%s/values.yaml' % (LAYER, name), ENVIRONMENT_VALUES]
    objects = decode_yaml_stream(helm(
        'deploy/charts/skip-service',
        name=name,
        namespace=NAMESPACE,
        values=values,
        set=['global.image.registry=%s' % IMAGE_REGISTRY, 'global.image.pullPolicy=IfNotPresent'],
    ))
    for path in listdir('%s/%s/manifests' % (LAYER, name)):
        objects += decode_yaml_stream(read_file(path))
    if ingress:
        objects += decode_yaml_stream(helm(
            'deploy/charts/ingress', name='%s-ingress' % name, namespace=NAMESPACE, values=values))

    selectors = []
    for o in [o for o in objects if o]:
        kind, meta = o['kind'], o['metadata']
        selector = '%s:%s' % (meta['name'], kind.lower())
        if kind not in CLUSTER_SCOPED:
            # helm template setzt keinen Namespace in die Objekte.
            meta['namespace'] = meta.get('namespace') or NAMESPACE
            selector += ':' + meta['namespace']
        if kind == 'CustomResourceDefinition':
            # `tilt down` soll vorhandene CapabilityClaims nicht mitloeschen.
            annotations = meta.get('annotations') or {}
            annotations['tilt.dev/down-policy'] = 'keep'
            meta['annotations'] = annotations
        if kind not in ['Deployment', 'Service']:
            selectors.append(selector)

    k8s_yaml(encode_yaml_stream([o for o in objects if o]))
    k8s_resource(workload or name, objects=selectors, labels=['control-plane'], **kwargs)


k8s_yaml(encode_yaml({'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': NAMESPACE}}))
k8s_resource(new_name='namespace', objects=['%s:namespace' % NAMESPACE], labels=['control-plane'])

service(
    'capability-operator',
    workload='skip-capability-operator',
    resource_deps=['namespace'],
)

service(
    'skip-api',
    resource_deps=['namespace'],
    port_forwards=['8000:8000'],
    links=[link('http://localhost:8000/docs', 'API-Docs')],
)

service(
    'skip-web',
    ingress=True,
    resource_deps=['skip-api'],
    links=[link('http://skip.localhost:8080', 'skip-web')],
)
