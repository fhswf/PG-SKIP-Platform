# KRO

[KRO](https://kro.run/) erzeugt aus einer `Application` (`kro.run/v1alpha1`) die
Kubernetes-Ressourcen einer App, die über SKIP gestartet wird. Nicht zu verwechseln mit der
`Application` von Argo CD (`argoproj.io`).

| | |
| --- | --- |
| Chart | `kro` 0.4.1 von `ghcr.io/kro-run/kro` (OCI) |
| Namespace | `kro` |
| Voraussetzungen | keine |

## Dateien

| Datei | Inhalt |
| --- | --- |
| `application.yaml` | Argo-CD-Application |
| `values.yaml` | Leer, es gelten die Standardwerte des Charts |
| `manifests/application-rgd.yaml` | `ResourceGraphDefinition`, die den Typ `Application` definiert |

## Erzeugte Ressourcen

`skip-api` legt je Komponente eines Templates eine `Application` an
(`services/skip-api/src/skip_api/deploy/render.py`). Daraus entstehen:

| Ressource | Bedingung |
| --- | --- |
| ServiceAccount, Deployment | immer |
| PersistentVolumeClaim | `storage.enabled: true` |
| Service | `servicePorts` ist nicht leer |
| Ingress | `ingress.enabled: true`, benötigt `servicePorts` |

`targetPort` in `servicePorts` muss der Name eines Ports sein, keine Nummer.

## Prüfen

```bash
kubectl get resourcegraphdefinitions          # STATE: Active
kubectl get applications.kro.run -A
kubectl -n kro logs deploy/kro
```

## Hinweise

- **Kein Upgrade ohne Anpassung:** Neuere Versionen (`registry.k8s.io/kro/charts`) lehnen
  `application-rgd.yaml` wegen strengerer Typprüfung ab.
- KRO hat mit den Standardwerten Vollzugriff auf den Cluster (`rbac.mode: unrestricted`).
- Argo CD löscht die `ResourceGraphDefinition` nicht automatisch (`Prune=false,Delete=false`).
- Die Version steht in `application.yaml` und `scripts/bootstrap.sh` und muss an beiden
  Stellen gleich sein.
