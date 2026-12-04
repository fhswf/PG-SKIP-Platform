# deploy

Alles, was Argo CD liest. Jede Komponente ist eine eigene Application; es gibt
kein Umbrella-Chart.

```text
deploy/
  bootstrap/root.yaml     # App-of-Apps, einmalig per kubectl (Ansible)
  appsets/
    infra.yaml            # eine Application je infra/<name>/app.yaml
    services.yaml         # eine Application je services/<name>/
  global/
    values.yaml           # .Values.global der eigenen Charts
    env/local.yaml  env/prod.yaml
  charts/
    skip-service/         # EIN Chart fuer skip-api, skip-web, capability-operator
    postgres/ silo/ qdrant/
    platform-config/      # SSO-Clients, Authentik-Blueprints, Application-RGD, CapabilityClaim-CRD
  infra/<name>/           # kro, postgres, silo, qdrant, platform-config, authentik, litellm
    app.yaml              # Chart (Fremd-Chart oder deploy/charts/<name>) und Namespace
    values.yaml
    env/<env>.yaml        # optional
  services/<name>/        # skip-api, skip-web, capability-operator
    values.yaml           # Image, Ports, Env, Secrets, RBAC, Ressourcen
    env/<env>.yaml        # optional
```

## Werte

Spaetere Dateien ueberschreiben fruehere:

1. `global/values.yaml`, `global/env/<env>.yaml` – nur fuer eigene Charts
   (`services/*` und `infra/*` mit `globalValues: true`). Fremd-Charts bekommen
   sie nicht, weil `global.image` dort die Images umbiegen wuerde.
2. `<art>/<name>/values.yaml`
3. `<art>/<name>/env/<env>.yaml`

Argo CD benutzt `env/prod.yaml`. Lokal (k3d, ohne Argo CD) installiert
`scripts/helm-component.sh <infra|services> <name> <template|upgrade>` dieselben
Komponenten mit `env/local.yaml` und den Secrets aus `.env`; `Tiltfile` und
`scripts/install-local.sh` rufen das Skript auf.

## Neue Komponente

- Eigener Dienst: `services/<name>/values.yaml` anlegen. Der Verzeichnisname ist
  Release- und Image-Name (`<global.image.registry>/<name>`).
- Infrastruktur: `infra/<name>/app.yaml` und `values.yaml` anlegen; lokal
  zusaetzlich in `Tiltfile` (`INFRA`) und `scripts/install-local.sh` eintragen.

Namespaces: Infrastruktur in `skip-infra` (KRO in `kro`), eigene Dienste in
`control-plane` (lokal `skip-control-plane`).

## Bestehenden Cluster umstellen

Ein Cluster, der noch mit den Umbrella-Charts lief, wird einmalig umgestellt:

1. `./scripts/bootstrap.sh` – das Playbook entfernt die alten Applications
   (`core-apps`, `skip-infra`, `control-plane`, `kro`) und das k3s-`HelmChart`
   von KRO, ohne Workloads zu loeschen, und wendet `bootstrap/root.yaml` an.
2. Die Release-Namen haben sich geaendert und damit die unveraenderlichen
   Selektoren. Deployments und StatefulSets einmal loeschen, Argo CD legt sie neu
   an; PVCs und Secrets behalten ihre Namen, Daten und Passwoerter bleiben:

   ```bash
   kubectl -n skip-infra delete deployment,statefulset --all
   kubectl -n control-plane delete deployment --all
   ```
