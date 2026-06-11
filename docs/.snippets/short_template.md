```python
# Kurzes Beispiel: Template-Loader (aus skip-backend)
def load_templates(charts_dir: Path) -> dict[str, Template]:
    registry: dict[str, Template] = {}
    if not charts_dir.exists():
        print(f"[warn] charts dir not found: {charts_dir}")
        return registry
    # ... (gekürzt) ...
```
