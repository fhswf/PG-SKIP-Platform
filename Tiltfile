config.define_bool('no-infra')
cfg = config.parse()

CLUSTER_CONTEXT = 'k3d-skip-local'
if k8s_context() != CLUSTER_CONTEXT:
    fail('Falscher kube-context %r, erwartet %r (make setup-local)' % (k8s_context(), CLUSTER_CONTEXT))

PLATFORM_HOST = 'localhost'
INFRA_NAMESPACE = 'skip-infra'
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
watch_settings(ignore=['deploy/apps/charts', 'deploy/infrastructure/charts',
                       'deploy/*/tmpcharts-*'])


KRO_INSTALL = ('helm upgrade --install kro oci://ghcr.io/kro-run/kro/kro --version 0.4.1 ' +
               '-n kro --create-namespace --wait')


if not cfg.get('no-infra', False):
    local_resource('kro', cmd=KRO_INSTALL, labels=['infra'])

    local_resource(
        'infra',
        resource_deps=['kro'],
        cmd=' '.join([
            'helm dependency build deploy/infrastructure &&',
            'helm upgrade --install skip-platform deploy/infrastructure',
            '-n %s --create-namespace --wait --timeout 15m' % INFRA_NAMESPACE,
            '-f deploy/infrastructure/values.yaml',
            '--set "authentik.server.ingress.hosts[0]=auth.%s"' % PLATFORM_HOST,
            '--set "authentik.authentik.secret_key=$AUTHENTIK_SECRET"',
            '--set "litellm.ingress.hosts[0].host=litellm.%s"' % PLATFORM_HOST,
            '--set "litellm.masterkey=$LITELLM_MASTER_KEY"',
            '--set "litellm.envVars.LITELLM_SALT_KEY=$LITELLM_SALT_KEY"',
            '--set "litellm.envVars.STORE_MODEL_IN_DB=$LITELLM_STORE_MODEL_IN_DB"',
            '--set "litellm.envVars.PROXY_BASE_URL=http://litellm.%s:8080"' % PLATFORM_HOST,
            '--set "platform.domain=%s"' % PLATFORM_HOST,
            '--set "sso.litellm.clientSecret=$LITELLM_OIDC_CLIENT_SECRET"',
            '--set "sso.skipPlatform.clientSecret=$SKIP_OIDC_CLIENT_SECRET"',
            '--set "sso.skipPlatform.apiToken=$AUTHENTIK_API_TOKEN"',
            '--set "silo.auth.rootUser=$S3_ACCESS_KEY"',
            '--set "silo.auth.rootPassword=$S3_SECRET_KEY"',
            '--set "silo.ingress.enabled=true"',
            '--set "silo.ingress.host=silo.%s"' % PLATFORM_HOST,
            '--set "qdrant.auth.apiKey=$QDRANT_API_KEY"',
            '--set "qdrant.ingress.enabled=true"',
            '--set "qdrant.ingress.host=qdrant.%s"' % PLATFORM_HOST,
        ]),
        env=secret_env,
        deps=['deploy/infrastructure'],
        ignore=['deploy/infrastructure/charts', 'deploy/infrastructure/tmpcharts-*'],
        labels=['infra'],
        links=[
            link('http://auth.%s:8080' % PLATFORM_HOST, 'authentik'),
            link('http://litellm.%s:8080/ui' % PLATFORM_HOST, 'litellm'),
            link('http://silo.%s:8080' % PLATFORM_HOST, 'silo-console'),
            link('http://qdrant.%s:8080/dashboard' % PLATFORM_HOST, 'qdrant-dashboard'),
        ],
    )
    infra_deps = ['infra']
else:
    infra_deps = []


# --- Images (Dockerfile.dev, Live-Update statt Rebuild) ---------------------

# uv-Workspace: beide Python-Images brauchen alle Workspace-Mitglieder.
PYTHON_CONTEXT = ['pyproject.toml', 'uv.lock', 'apps/skip-api', 'apps/capability-operator',
                  'packages', 'plugins']
PYTHON_DEPS_FILES = ['pyproject.toml', 'uv.lock', 'apps/skip-api/pyproject.toml',
                     'apps/capability-operator/pyproject.toml',
                     'packages/skip-capability-sdk/pyproject.toml',
                     'plugins/capabilities/litellm/pyproject.toml',
                     'plugins/capabilities/qdrant/pyproject.toml']
PYTHON_LIVE_UPDATE = [
    # Neue Abhaengigkeiten: Image neu bauen (uv sync)
    fall_back_on(PYTHON_DEPS_FILES),
    # Workspace ist editable installiert; uvicorn bzw. watchfiles laden neu.
    sync('apps/skip-api', '/app/apps/skip-api'),
    sync('apps/capability-operator', '/app/apps/capability-operator'),
    sync('packages', '/app/packages'),
    sync('plugins', '/app/plugins'),
]

# skip-api liest den Template-Katalog aus dem lokalen templates/ (siehe
# templateSources unten); Aenderungen werden nach /app/templates synchronisiert.
docker_build(
    '%s/skip-api' % IMAGE_REGISTRY,
    '.',
    dockerfile='apps/skip-api/Dockerfile.dev',
    only=PYTHON_CONTEXT + ['templates'],
    live_update=PYTHON_LIVE_UPDATE + [sync('templates', '/app/templates')],
)

docker_build(
    '%s/capability-operator' % IMAGE_REGISTRY,
    '.',
    dockerfile='apps/capability-operator/Dockerfile.dev',
    only=PYTHON_CONTEXT,
    live_update=PYTHON_LIVE_UPDATE,
)

docker_build(
    '%s/skip-web' % IMAGE_REGISTRY,
    'apps/skip-web',
    dockerfile='apps/skip-web/Dockerfile.dev',
    live_update=[
        # Abhaengigkeiten und Vite-/SvelteKit-Konfiguration: Image neu bauen
        fall_back_on(['apps/skip-web/package.json', 'apps/skip-web/package-lock.json',
                      'apps/skip-web/vite.config.ts', 'apps/skip-web/svelte.config.js']),
        # Vite-Dev-Server mit HMR
        sync('apps/skip-web/src', '/app/src'),
        sync('apps/skip-web/static', '/app/static'),
    ],
)


# --- Apps (skip-api, skip-web, capability-operator) ------------------------

for path in ['deploy/apps/Chart.yaml', 'deploy/apps/values.yaml', 'deploy/apps/skip-api',
             'deploy/apps/skip-web', 'deploy/apps/capability-operator']:
    watch_file(path)

apps_yaml = local(
    ' '.join([
        'helm dependency build deploy/apps >/dev/null &&',
        'helm template skip-control-plane deploy/apps -n %s --include-crds' % APPS_NAMESPACE,
        '-f deploy/apps/values.yaml',
        '--set "global.platform.domain=%s"' % PLATFORM_HOST,
        '--set "global.infraNamespace=%s"' % INFRA_NAMESPACE,
        '--set "global.image.registry=%s"' % IMAGE_REGISTRY,
        '--set "global.image.tag=dev"',
        '--set "skip-api.config.SKIP_ENV=local"',
        '--set-json \'skip-api.templateSources=[{"name":"local","type":"local","path":"/app/templates"}]\'',
        '--set "skip-api.secret.s3AccessKey=$S3_ACCESS_KEY"',
        '--set "skip-api.secret.s3SecretKey=$S3_SECRET_KEY"',
        '--set "skip-api.secret.authentikApiToken=$AUTHENTIK_API_TOKEN"',
        '--set "skip-web.secret.oidcClientSecret=$SKIP_OIDC_CLIENT_SECRET"',
        '--set "capability-operator.secret.litellmMasterKey=$LITELLM_MASTER_KEY"',
        '--set "capability-operator.secret.qdrantApiKey=$QDRANT_API_KEY"',
    ]),
    env=secret_env,
    echo_off=True,
    quiet=True,
)

# helm template setzt keinen Namespace in die Objekte; wie bei `helm install -n`
# landen alle namespaced Objekte in APPS_NAMESPACE.
CLUSTER_SCOPED = ['Namespace', 'CustomResourceDefinition', 'ClusterRole', 'ClusterRoleBinding']
objects = [o for o in decode_yaml_stream(apps_yaml) if o]
for o in objects:
    if o['kind'] not in CLUSTER_SCOPED:
        o['metadata']['namespace'] = APPS_NAMESPACE
objects.insert(0, {'apiVersion': 'v1', 'kind': 'Namespace', 'metadata': {'name': APPS_NAMESPACE}})
k8s_yaml(encode_yaml_stream(objects))

k8s_resource(
    new_name='skip-control-plane-base',
    objects=[
        '%s:namespace' % APPS_NAMESPACE,
        'capabilityclaims.platform.skip.io:customresourcedefinition',
    ],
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
