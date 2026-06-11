mkdocs_config := "mkdocs.yml"
mkdocs_addr := "127.0.0.1:8000"
site_dir := "site"

default:
    just --list

docs-start:
    uv run --group docs mkdocs serve -f "{{mkdocs_config}}" -a "{{mkdocs_addr}}"

docs-stop:
    @pkill -f 'mkdocs serve -f {{mkdocs_config}}' 2>/dev/null || true

docs-clean: docs-stop
    @rm -rf "{{site_dir}}"
