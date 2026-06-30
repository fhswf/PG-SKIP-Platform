# import asyncio
# import uuid
# from contextlib import asynccontextmanager
# from datetime import datetime, timezone
# from pathlib import Path
# from typing import Any, Literal

# import yaml
# from fastapi.responses import StreamingResponse
# from pydantic import BaseModel, Field, ValidationError
# DRY_RUN = False
# CHARTS_DIR = Path(__file__).parent.parent / "charts"
# class ConfigField(BaseModel):
#     key: str
#     label: str
#     type: Literal["text", "select", "number"]
#     default: str
#     options: list[str] = []
#     hint: str = ""
#     required: bool = True
# class Template(BaseModel):
#     id: str
#     name: str
#     description: str
#     services: list[str]
#     fields: list[ConfigField]
#     ingress_host_key: str = ""
#     routing: Literal["path", "host"] = "path"
# class DeployRequest(BaseModel):
#     template_id: str
#     release_name: str = Field(..., pattern=r"^[a-z0-9\-]+$")
#     namespace: str = Field(..., pattern=r"^[a-z0-9\-]+$")
#     values: dict[str, Any] = {}
# class Deployment(BaseModel):
#     id: str
#     template_id: str
#     release_name: str
#     namespace: str
#     status: Literal["deploying", "deployed", "failed", "uninstalling", "uninstalled"]
#     created_at: str
#     url: str
# def load_templates(charts_dir: Path) -> dict[str, Template]:
#     """
#     Scan charts_dir for subdirectories that contain a template.yaml.
#     Parse each one into a Template object and return a {id: Template} map.
#     Missing or malformed template.yaml files are skipped with a warning.
#     """
#     registry: dict[str, Template] = {}
#     if not charts_dir.exists():
#         print(f"[warn] charts dir not found: {charts_dir}")
#         return registry
#     for path in sorted(charts_dir.iterdir()):
#         spec = path / "template.yaml"
#         if not path.is_dir() or not spec.exists():
#             continue
#         try:
#             data = yaml.safe_load(spec.read_text())
#             t = Template.model_validate(data)
#             registry[t.id] = t
#             print(f"[templates] loaded '{t.id}' ({len(t.fields)} fields)")
#         except (yaml.YAMLError, ValidationError) as exc:
#             print(f"[warn] skipping {spec}: {exc}")
#     return registry
# TEMPLATE_MAP: dict[str, Template] = {}
# @asynccontextmanager
# async def lifespan(app: FastAPI):
#     TEMPLATE_MAP.update(load_templates(CHARTS_DIR))
#     yield
# _deployments: dict[str, Deployment] = {}
# def _get_dep(dep_id: str) -> Deployment:
#     dep = _deployments.get(dep_id)
#     if not dep:
#         raise HTTPException(404, f"Deployment '{dep_id}' not found")
#     return dep
from bootstrap import get_template_service, get_application_service, get_deployment_service
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, ValidationError
from skip_sdk import ApplicationConfiguration
from templates.service import TemplateService, ApplicationService, DeploymentService
from templates.definition import ApplicationDefinition, ApplicationState
from templates.storage import ApplicationNotFoundError


class TemplateResponse(BaseModel):
    id: str
    name: str
    version: str
    description: str

app = FastAPI(
    title="SKIP API",
    version="0.1.0",
    description=(
        "Deploy Helm-based app templates to Kubernetes. "
        "Templates are auto-discovered from `charts/*/template.yaml`."
    ),
)


@app.get("/healthz", tags=["Status"])
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/templates", response_model=list[TemplateResponse], tags=["Templates"])
def list_templates(template_service: TemplateService = Depends(get_template_service)):
    return [
        TemplateResponse(id=t.id, name=t.name, version=t.version, description=t.description)
        for t in template_service.list_templates()
    ]

@app.get("/api/templates/{template_id}", response_model=TemplateResponse, tags=["Templates"])
def get_template(template_id: str, template_service: TemplateService = Depends(get_template_service)):
    template = template_service.get_template(template_id)
    if not template:
        raise HTTPException(404, f"Template '{template_id}' not found")
    return TemplateResponse(
        id=template.id,
        name=template.name,
        version=template.version,
        description=template.description
    )

@app.post("/api/templates/reload", tags=["Templates"])
def reload_templates(template_service: TemplateService = Depends(get_template_service)):
    template_service.reload_templates()
    return {"message": "Templates reloaded successfully."}

@app.post("/api/application/create/{template_id}", tags=["Application"])
def create_application(template_id: str, 
                       request: ApplicationConfiguration,
                       application_service: ApplicationService = Depends(get_application_service), 
                       template_service: TemplateService = Depends(get_template_service)):
    # Implementation for create the ApplicationDefinition basend on the template_id and the config provided by the user
    template = template_service.get_template(template_id)
    if not template:
        raise HTTPException(404, f"Template '{template_id}' not found")
    try:
        config = template_service.validate_config(template_id, request.config)
    except ValidationError as exc:
        raise HTTPException(400, detail=exc.errors())
    spec = template_service.build(template_id, request.config)
    application = application_service.create_application(
        template_id=template_id,
        application_name=request.app_name,
        config=config,
        spec=spec
        )
    return {"message": f"Application '{application.app_name}' created successfully."}
# Getestet: 
# jupyter_template
#{
#  "app_name": "my-jupyter-app",
#  "config": {
#    "app_name": "my-jupyter-app",
#    "cpu_cores": "1",
#    "memory_limit": "2Gi",
#    "extra_packages": ["numpy", "pandas", "matplotlib"]
#  }
#}

@app.get("/api/application/{app_name}", tags=["Application"])
def get_application(app_name: str, application_service: ApplicationService = Depends(get_application_service)):
    # Implementation for getting an application
    application = application_service.get_application(app_name)
    return application

@app.get("/api/application", tags=["Application"])
def list_applications(application_service: ApplicationService = Depends(get_application_service)):
    # Implementation for listing all applications
    return application_service.list_applications()

@app.delete("/api/application/{app_name}", tags=["Application"])
def delete_application(app_name: str, application_service: ApplicationService = Depends(get_application_service)):
    # Implementation for deleting an application
    application_service.delete_application(app_name)
    return {"message": f"Application '{app_name}' deleted successfully."}

@app.post("/api/application/deploy/{app_name}", tags=["Application"])
async def render_and_deploy_application(
    app_name: str,
    deployment_service: DeploymentService = Depends(get_deployment_service),
):
    try:
        deployment = await deployment_service.deploy_application(app_name)
    except ApplicationNotFoundError as exc:
        raise HTTPException(404, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))

    return {
        "message": f"Deployment for '{app_name}' started successfully.",
        "deployment": deployment,
    }

@app.get("/api/deployment", tags=["Deployment"])
def list_deployments(deployment_service: DeploymentService = Depends(get_deployment_service)):
    return deployment_service.list_deployments()

@app.get("/api/deployment/{app_name}", tags=["Deployment"])
def get_deployment(app_name: str, deployment_service: DeploymentService = Depends(get_deployment_service)):
    try:
        deployment = deployment_service.get_deployment(app_name)
    except ApplicationNotFoundError as exc:
        raise HTTPException(404, str(exc))
    return deployment

@app.post("/api/deployment/delete/{app_name}", tags=["Deployment"])
async def delete_deployment(
    app_name: str,
    deployment_service: DeploymentService = Depends(get_deployment_service),
):
    try:
        await deployment_service.delete_deployment(app_name)
    except ApplicationNotFoundError as exc:
        raise HTTPException(404, str(exc))

    return {
        "message": f"Deployment for '{app_name}' deleted successfully.",
    }
# @app.get("/api/templates", response_model=list[Template], tags=["templates"])
# def list_templates():
#     """List all templates discovered in the charts directory."""
#     return list(TEMPLATE_MAP.values())


# @app.get("/api/templates/{template_id}", response_model=Template, tags=["templates"])
# def get_template(template_id: str):
#     """Get a single template with its config field definitions."""
#     t = TEMPLATE_MAP.get(template_id)
#     if not t:
#         raise HTTPException(404, f"Template '{template_id}' not found")
#     return t


# @app.post("/api/templates/reload", tags=["templates"])
# def reload_templates():
#     """
#     Re-scan the charts directory and rebuild the template registry.
#     Useful during development when you add or edit a template.yaml.
#     """
#     TEMPLATE_MAP.clear()
#     TEMPLATE_MAP.update(load_templates(CHARTS_DIR))
#     return {"loaded": list(TEMPLATE_MAP.keys())}


# @app.get("/api/deployments", response_model=list[Deployment], tags=["deployments"])
# def list_deployments():
#     """List all deployments."""
#     return list(_deployments.values())


# @app.get("/api/deployments/{dep_id}", response_model=Deployment, tags=["deployments"])
# def get_deployment(dep_id: str):
#     """Get a single deployment by ID."""
#     return _get_dep(dep_id)


# @app.post(
#     "/api/deployments",
#     tags=["deployments"],
#     response_class=StreamingResponse,
#     responses={
#         200: {
#             "description": (
#                 "SSE stream of helm output.\n\n"
#                 "Each event: `data: <line>`\n\n"
#                 "Final event: `data: __DONE__:deployed` or `data: __DONE__:failed`"
#             ),
#             "content": {"text/event-stream": {}},
#         }
#     },
# )
# async def create_deployment(req: DeployRequest):
#     """
#     Deploy a template. Streams `helm install` output as Server-Sent Events.

#     ```bash
#     curl -N -X POST http://localhost:8000/api/deployments \\
#       -H 'Content-Type: application/json' \\
#       -d '{
#         "template_id": "llm-chatbot",
#         "release_name": "my-chat",
#         "namespace": "chat",
#         "values": {"ollama.model": "mistral"}
#       }'
#     ```
#     """
#     if req.template_id not in TEMPLATE_MAP:
#         raise HTTPException(404, f"Template '{req.template_id}' not found")

#     template = TEMPLATE_MAP[req.template_id]
#     if template.routing == "host":
#         host = f"{req.release_name}-{req.namespace}.skip"
#         url = f"http://{host}"
#     else:
#         host = "skip"
#         url = f"http://skip/apps/{req.namespace}/{req.release_name}"

#     dep = Deployment(
#         id=str(uuid.uuid4())[:8],
#         template_id=req.template_id,
#         release_name=req.release_name,
#         namespace=req.namespace,
#         status="deploying",
#         created_at=datetime.now(timezone.utc).isoformat(),
#         url=url,
#     )
#     _deployments[dep.id] = dep

#     if template.ingress_host_key:
#         req.values[template.ingress_host_key] = host

#     async def stream():
#         try:
#             async for line in _run_helm(req, dep):
#                 yield f"data: {line}\n\n"
#         except Exception as exc:
#             dep.status = "failed"
#             yield f"data: ERROR: {exc}\n\n"
#             yield "data: __DONE__:failed\n\n"
#             return
#         yield f"data: __DONE__:{dep.status}\n\n"

#     return StreamingResponse(stream(), media_type="text/event-stream")


# @app.delete("/api/deployments/{dep_id}", status_code=202, tags=["deployments"])
# async def delete_deployment(dep_id: str):
#     """Uninstall a release via `helm uninstall`. Streams output as SSE."""
#     dep = _get_dep(dep_id)
#     dep.status = "uninstalling"

#     async def stream():
#         cmd = ["helm", "uninstall", dep.release_name, "--namespace", dep.namespace]
#         yield f"data: $ {' '.join(cmd)}\n\n"
#         if DRY_RUN:
#             await asyncio.sleep(0.3)
#             yield f'data: release "{dep.release_name}" uninstalled\n\n'
#             dep.status = "uninstalled"
#         else:
#             proc = await asyncio.create_subprocess_exec(
#                 *cmd,
#                 stdout=asyncio.subprocess.PIPE,
#                 stderr=asyncio.subprocess.STDOUT,
#             )
#             async for raw in proc.stdout:
#                 yield f"data: {raw.decode().rstrip()}\n\n"
#             await proc.wait()
#             dep.status = "uninstalled" if proc.returncode == 0 else "failed"
#         yield f"data: __DONE__:{dep.status}\n\n"

#     return StreamingResponse(stream(), media_type="text/event-stream")


# @app.get("/api/hosts", tags=["deployments"])
# def get_hosts_entries():
#     """
#     Return /etc/hosts lines required for all active host-routed deployments.

#     ```bash
#     curl -s http://localhost:8000/api/hosts
#     # paste the output into /etc/hosts or run:
#     curl -s http://localhost:8000/api/hosts | sudo tee -a /etc/hosts
#     ```
#     """
#     minikube_ip = "$(minikube ip)"
#     lines: list[str] = []
#     for dep in _deployments.values():
#         if dep.status in ("uninstalling", "uninstalled"):
#             continue
#         template = TEMPLATE_MAP.get(dep.template_id)
#         if template and template.routing == "host":
#             from urllib.parse import urlparse

#             hostname = urlparse(dep.url).hostname
#             lines.append(f"{minikube_ip} {hostname}")
#     return {
#         "entries": lines,
#         "hint": "Replace $(minikube ip) with the output of `minikube ip`",
#     }


# # ── Helm helpers ──────────────────────────────────────────────────────────────


# async def _run_helm(req: DeployRequest, dep: Deployment):
#     chart_path = CHARTS_DIR / req.template_id
#     set_flags: list[str] = []
#     for k, v in req.values.items():
#         set_flags += ["--set", f"{k}={v}"]

#     cmd = [
#         "helm",
#         "install",
#         req.release_name,
#         str(chart_path),
#         "--namespace",
#         req.namespace,
#         "--create-namespace",
#         "--wait",
#         "--timeout",
#         "10m",
#         *set_flags,
#     ]
#     yield f"$ {' '.join(cmd)}"

#     if DRY_RUN or not chart_path.exists():
#         async for line in _simulate(req):
#             yield line
#         dep.status = "deployed"
#         return

#     proc = await asyncio.create_subprocess_exec(
#         *cmd,
#         stdout=asyncio.subprocess.PIPE,
#         stderr=asyncio.subprocess.STDOUT,
#     )
#     async for raw in proc.stdout:
#         yield raw.decode().rstrip()
#     await proc.wait()
#     dep.status = "deployed" if proc.returncode == 0 else "failed"


# async def _simulate(req: DeployRequest):
#     """Fake helm output for dry-run / demo mode."""
#     url = f"http://skip/apps/{req.namespace}/{req.release_name}"
#     for line in [
#         f"creating namespace {req.namespace}",
#         "applying PersistentVolumeClaims",
#         "deployment.apps created",
#         "waiting for pods to be ready...",
#         f"NAME: {req.release_name}",
#         f"NAMESPACE: {req.namespace}",
#         "STATUS: deployed  REVISION: 1",
#         f"App URL → {url}",
#     ]:
#         await asyncio.sleep(0.15)
#         yield line


# if __name__ == "__main__":
#     import uvicorn

#     uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
