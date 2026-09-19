from contextlib import asynccontextmanager

from fastapi import FastAPI
from kubernetes import config

from deploy.api import router as deploy_router
from templates.api import router as templates_router
from user.api import router as user_router


def _load_kubernetes_config() -> None:
    try:
        config.load_incluster_config()
    except config.ConfigException:
        config.load_kube_config()


@asynccontextmanager
async def lifespan(_: FastAPI):
    _load_kubernetes_config()
    yield


app = FastAPI(
    title="SKIP platform backend",
    version="0.2.0",
    description="Skip platform backend",
    lifespan=lifespan,
)
app.include_router(templates_router)
app.include_router(deploy_router)
app.include_router(user_router)



@app.get("/healthz", tags=["Status"])
def healthz() -> dict[str, str]:
    return {"status": "ok"}
