from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from skip_api.applications.router import router as applications_router
from skip_api.capabilities.router import router as capabilities_router
from skip_api.catalog.options import OptionsUnavailableError
from skip_api.catalog.router import router as catalog_router

app = FastAPI(
    title="SKIP platform backend",
    version="0.3.0",
    description=(
        "Skip platform backend: app template catalog, application instances "
        "and platform capabilities."
    ),
)


@app.exception_handler(OptionsUnavailableError)
async def options_unavailable(_: Request, error: OptionsUnavailableError) -> JSONResponse:
    # Ohne Auswahllisten (z. B. Modelle) kein Formular und keine Validierung
    return JSONResponse(status_code=503, content={"detail": str(error)})


app.include_router(catalog_router, prefix="/api/v1")
app.include_router(applications_router, prefix="/api/v1")
app.include_router(capabilities_router, prefix="/api/v1")


@app.get("/healthz", tags=["Status"])
def healthz() -> dict[str, str]:
    return {"status": "ok"}
