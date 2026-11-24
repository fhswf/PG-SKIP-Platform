# Marimo Notebook

- **Template-Pfad**: `templates/marimo/`
- **Template-Name**: `marimo`
- **Version**: `0.1.0`
- **Kategorien**: `development`, `data-science`

---

## Beschreibung

Reaktives Python-Notebook für reproduzierbare Data-Science-Workflows und interaktive Web-Apps. Änderungen an einer Zelle aktualisieren abhängige Zellen automatisch.

---

## Parameter

| Parameter | Typ | Standard | Beschreibung |
| :--- | :--- | :--- | :--- |
| `size` | `enum` | `small` | Ressourcenprofil (`small`: 0.5 CPU / 1 GiB, `medium`: 1 CPU / 2 GiB, `large`: 2 CPU / 4 GiB) |
| `storageSize` | `string` | `1Gi` | Größe des persistenten Speichers (`/home/marimo/work`) |

---

## Komponenten & Image

- **Komponente**: `marimo` (HTTP-Ingress)
- **Container-Image**: Eigenes Image definiert unter `templates/marimo/image/`.
