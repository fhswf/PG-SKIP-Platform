config.define_bool('no-infra')
cfg = config.parse()

CLUSTER_CONTEXT = 'k3d-skip-local'
if k8s_context() != CLUSTER_CONTEXT:
    fail('Falscher kube-context %r, erwartet %r (make setup-local)' % (k8s_context(), CLUSTER_CONTEXT))

PLATFORM_HOST = 'localhost'
APPS_NAMESPACE = 'skip-control-plane'
# Platzhalter-Registry; Tilt ersetzt die Image-Referenzen durch die k3d-Registry.
IMAGE_REGISTRY = 'skip-dev'


def read_env(path):
    """Liest KEY=VALUE-Zeilen (wie example.env), ohne Kommentare."""
    env = {}
    for line in str(read_file(path, '')).splitlines():
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        value = value.split(' #')[0].strip().strip('"').strip("'")
        env[key.strip()] = value
    return env


env = read_env('.env')
for key in ['AUTHENTIK_SECRET', 'LITELLM_MASTER_KEY', 'LITELLM_SALT_KEY',
            'LITELLM_OIDC_CLIENT_SECRET', 'SKIP_OIDC_CLIENT_SECRET', 'S3_SECRET_KEY',
            'QDRANT_API_KEY']:
    if not env.get(key):
        fail('%s fehlt in .env (Vorlage: example.env)' % key)

secret_env = {
    'AUTHENTIK_SECRET': env['AUTHENTIK_SECRET'],
    'LITELLM_MASTER_KEY': env['LITELLM_MASTER_KEY'],
    'LITELLM_SALT_KEY': env['LITELLM_SALT_KEY'],
    'LITELLM_STORE_MODEL_IN_DB': env.get('LITELLM_STORE_MODEL_IN_DB') or 'True',
    'LITELLM_OIDC_CLIENT_SECRET': env['LITELLM_OIDC_CLIENT_SECRET'],
    'SKIP_OIDC_CLIENT_SECRET': env['SKIP_OIDC_CLIENT_SECRET'],
    'AUTHENTIK_API_TOKEN': env.get('AUTHENTIK_API_TOKEN', ''),
    'S3_ACCESS_KEY': env.get('S3_ACCESS_KEY') or 'admin',
    'S3_SECRET_KEY': env['S3_SECRET_KEY'],
    'QDRANT_API_KEY': env['QDRANT_API_KEY'],
}
secret_env['APPS_NAMESPACE'] = APPS_NAMESPACE

# Jede Komponente ist ein eigenes Helm-Release; scripts/helm-component.sh setzt
# die Werte-Kette (deploy/global, deploy/<art>/<name>, env/local.yaml) und die
# Secrets aus .env.
HELM = 'scripts/helm-component.sh'

# Infrastruktur (deploy/infra): Name -> Abhaengigkeiten
INFRA = {
    'kro': [],
    'postgres': [],
    'silo': [],
    'qdrant': [],
    # Application-RGD braucht die KRO-CRDs
    'platform-config': ['kro'],
    'authentik': ['postgres', 'platform-config'],
    'litellm': ['postgres', 'platform-config'],
}
# Eigene Charts und, fuer platform-config, die globalen Werte
INFRA_EXTRA_WATCH = {
    'postgres': ['deploy/charts/postgres'],
    'silo': ['deploy/charts/silo'],
    'qdrant': ['deploy/charts/qdrant'],
    'platform-config': ['deploy/charts/platform-config', 'deploy/global'],
}
INFRA_LINKS = {
    'authentik': [link('http://auth.%s:8080' % PLATFORM_HOST, 'authentik')],
    'litellm': [link('http://litellm.%s:8080/ui' % PLATFORM_HOST, 'litellm')],
    'silo': [link('http://silo.%s:8080' % PLATFORM_HOST, 'silo-console')],
    'qdrant': [link('http://qdrant.%s:8080/dashboard' % PLATFORM_HOST, 'qdrant-dashboard')],
}

if not cfg.get('no-infra', False):
    for name, deps in INFRA.items():
        local_resource(
            name,
            resource_deps=deps,
            cmd='%s infra %s upgrade --wait --timeout 15m' % (HELM, name),
            env=secret_env,
            deps=['deploy/infra/%s' % name] + INFRA_EXTRA_WATCH.get(name, []),
            labels=['infra'],
            links=INFRA_LINKS.get(name, []),
        )
    infra_deps = INFRA.keys()
else:
    infra_deps = []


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

# skip-api liest den Template-Katalog aus dem lokalen templates/ (siehe
# templateSources unten); Aenderungen werden nach /app/templates synchronisiert.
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


# --- Apps (skip-api, skip-web, capability-operator) ------------------------

for path in ['deploy/charts/skip-service', 'deploy/global', 'deploy/services']:
    watch_file(path)

# Zusaetzliche Helm-Argumente je Dienst. skip-api liest den Katalog aus dem
# per Live-Update synchronisierten /app/templates.
SERVICES = {
    'skip-api': '--set-json \'templateSources=[{"name":"local","type":"local","path":"/app/templates"}]\'',
    'skip-web': '',
    'capability-operator': '',
}

objects = []
for name, extra_args in SERVICES.items():
    rendered = local(
        ' '.join([
            '%s services %s template' % (HELM, name),
            '--set "global.image.registry=%s"' % IMAGE_REGISTRY,
            '--set "global.image.pullPolicy=IfNotPresent"',
            extra_args,
        ]),
        env=secret_env,
        echo_off=True,
        quiet=True,
    )
    objects += [o for o in decode_yaml_stream(rendered) if o]

# helm template setzt keinen Namespace in die Objekte; wie bei `helm install -n`
# landen alle namespaced Objekte in APPS_NAMESPACE.
CLUSTER_SCOPED = ['Namespace', 'CustomResourceDefinition', 'ClusterRole', 'ClusterRoleBinding']
for o in objects:
    if o['kind'] not in CLUSTER_SCOPED:
        o['metadata']['namespace'] = APPS_NAMESPACE
objects.insert(0, {'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': APPS_NAMESPACE}})
k8s_yaml(encode_yaml_stream(objects))

# Die CapabilityClaim-CRD kommt aus platform-config (Infrastruktur).
k8s_resource(
    new_name='skip-control-plane-base',
    objects=['%s:namespace' % APPS_NAMESPACE],
    labels=['apps'],
)

k8s_resource(
    'skip-api',
    objects=[
        'skip-api:serviceaccount', 'skip-api:clusterrole', 'skip-api:clusterrolebinding',
        'skip-api:secret', 'skip-api-config:configmap', 'skip-api-template-sources:configmap',
    ],
    resource_deps=infra_deps + ['skip-control-plane-base'],
    port_forwards=['8000:8000'],
    links=[link('http://localhost:8000/docs', 'API-Docs')],
    labels=['apps'],
)

k8s_resource(
    'skip-web',
    objects=['skip-web:secret', 'skip-web-config:configmap', 'skip-web:ingress'],
    resource_deps=['skip-api'],
    links=[link('http://skip.%s:8080' % PLATFORM_HOST, 'skip-web')],
    labels=['apps'],
)

k8s_resource(
    'skip-capability-operator',
    objects=[
        'skip-capability-operator:serviceaccount',
        'skip-capability-operator:clusterrole',
        'skip-capability-operator:clusterrolebinding',
        'skip-capability-operator:secret',
    ],
    resource_deps=infra_deps + ['skip-control-plane-base'],
    labels=['apps'],
)
