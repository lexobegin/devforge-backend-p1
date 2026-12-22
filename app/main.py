# app/main.py
"""
Punto de entrada de DevForge AI (backend FastAPI, Capa 1).

Responsabilidades:
- Crear la instancia FastAPI con metadata y documentación.
- Configurar CORS, middleware y manejadores de errores.
- Registrar todos los routers de la API v1.
- Registrar el router WebSocket de colaboración.
- Exponer endpoints base (root + health).
- Registrar los hooks de ciclo de vida (DB init/close).
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.core.exceptions import register_exception_handlers
from app.database import close_db, init_db

# ----------------------------------------------------------------------
# Logging
# ----------------------------------------------------------------------
logging.basicConfig(level=settings.LOG_LEVEL, format=settings.LOG_FORMAT)
logger = logging.getLogger("devforge")


# ----------------------------------------------------------------------
# Ciclo de vida (lifespan)
# ----------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Iniciando DevForge AI backend (env=%s)", settings.APP_ENV)
    await init_db()
    logger.info("Conexión a PostgreSQL verificada.")
    try:
        yield
    finally:
        await close_db()
        logger.info("Conexión a PostgreSQL cerrada. Hasta luego.")


# ----------------------------------------------------------------------
# Instancia FastAPI
# ----------------------------------------------------------------------
app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description=(
        "Backend de la plataforma CASE colaborativa DevForge AI: "
        "usuarios, proyectos, modelado UML colaborativo, trazabilidad, "
        "generación automática de backend Spring Boot, IA asistente y "
        "sincronización offline."
    ),
    docs_url="/docs" if not settings.IS_PRODUCTION else None,
    redoc_url="/redoc" if not settings.IS_PRODUCTION else None,
    openapi_url="/openapi.json" if not settings.IS_PRODUCTION else None,
    lifespan=lifespan,
)


# ----------------------------------------------------------------------
# CORS
# ----------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=settings.CORS_ALLOW_CREDENTIALS,
    allow_methods=settings.CORS_ALLOW_METHODS,
    allow_headers=settings.CORS_ALLOW_HEADERS,
)


# ----------------------------------------------------------------------
# Manejadores de errores personalizados
# ----------------------------------------------------------------------
register_exception_handlers(app)


# ----------------------------------------------------------------------
# Routers (API v1)
# ----------------------------------------------------------------------
from app.api.v1 import (  # noqa: E402
    ai_vision_router,
    auditoria_router,
    auth_router,
    colaboracion_router,
    diagramas_router,
    generacion_router,
    ia_router,
    intercambio_router,
    notificaciones_router,
    proyectos_router,
    sincronizacion_router,
    trazabilidad_router,
    usuarios_router,
)

# --- A. Usuarios y Seguridad ---
app.include_router(
    auth_router.router,
    prefix=f"{settings.API_V1_PREFIX}/auth",
    tags=["Auth"],
)
app.include_router(
    usuarios_router.router,
    prefix=f"{settings.API_V1_PREFIX}/usuarios",
    tags=["Usuarios"],
)

# --- B. Proyectos y Colaboración ---
app.include_router(
    proyectos_router.router,
    prefix=f"{settings.API_V1_PREFIX}/proyectos",
    tags=["Proyectos"],
)
app.include_router(
    colaboracion_router.router,
    prefix=f"{settings.API_V1_PREFIX}/colaboracion",
    tags=["Colaboración"],
)

# --- C. Modelado UML ---
app.include_router(
    diagramas_router.router,
    prefix=f"{settings.API_V1_PREFIX}/diagramas",
    tags=["Diagramas UML"],
)

# --- D. Trazabilidad ---
app.include_router(
    trazabilidad_router.router,
    prefix=f"{settings.API_V1_PREFIX}/trazabilidad",
    tags=["Trazabilidad"],
)

# --- E. Intercambio ---
app.include_router(
    intercambio_router.router,
    prefix=f"{settings.API_V1_PREFIX}/intercambio",
    tags=["Intercambio XMI"],
)

# --- F. Generación ---
app.include_router(
    generacion_router.router,
    prefix=f"{settings.API_V1_PREFIX}/generacion",
    tags=["Generación de Código"],
)

# --- G. IA ---
app.include_router(
    ia_router.router,
    prefix=f"{settings.API_V1_PREFIX}/ia",
    tags=["IA (voz/texto)"],
)
app.include_router(
    ai_vision_router.router,
    prefix=f"{settings.API_V1_PREFIX}/ai-vision",
    tags=["IA Visión (boceto)"],
)

# --- H. Sincronización ---
app.include_router(
    sincronizacion_router.router,
    prefix=f"{settings.API_V1_PREFIX}/sincronizacion",
    tags=["Sincronización Offline"],
)

# --- I. Notificaciones ---
app.include_router(
    notificaciones_router.router,
    prefix=f"{settings.API_V1_PREFIX}/notificaciones",
    tags=["Notificaciones"],
)

# --- Administración y Auditoría ---
app.include_router(
    auditoria_router.router,
    prefix=f"{settings.API_V1_PREFIX}/auditoria",
    tags=["Auditoría"],
)


# ----------------------------------------------------------------------
# WebSocket (colaboración en tiempo real)
# ----------------------------------------------------------------------
# Se activará cuando implementemos app/websocket/collaboration_ws.py
from app.websocket import collaboration_ws
app.include_router(collaboration_ws.router)


# ----------------------------------------------------------------------
# Archivos exportados (XMI/XML) — se sirven en:
#   http://<backend>/exports/<archivo>.xmi
# Igual que el campo download_url que devuelve el endpoint de exportación.
# La carpeta se ancla a la raíz del backend (no al cwd del proceso).
#
# IMPORTANTE: se usa una subclase que fuerza el header
# `Content-Disposition: attachment` para que el NAVEGADOR DESCARGUE el
# archivo en vez de abrir una pestaña mostrando el código XML.
# ----------------------------------------------------------------------
_exports_dir = settings.EXPORT_DIR_ABS
_exports_dir.mkdir(parents=True, exist_ok=True)


class DescargasStaticFiles(StaticFiles):
    """StaticFiles que fuerza la descarga directa de los archivos servidos.

    Por defecto, StaticFiles sirve los .xml/.xmi con media type text/xml y
    sin Content-Disposition, por lo que el navegador los RENDERIZA en una
    pestaña. Con `attachment` el navegador los descarga directamente.

    Se sobreescribe `get_response` (async en todas las versiones de
    Starlette) para no acoplarnos a la firma de `file_response`, que
    cambió de async a sync entre versiones.
    """

    async def get_response(self, path: str, scope):  # type: ignore[override]
        response = await super().get_response(path, scope)

        # Solo tocamos respuestas exitosas (no 304/404)
        if getattr(response, "status_code", 500) == 200:
            nombre = Path(path).name
            response.headers["Content-Disposition"] = (
                f'attachment; filename="{nombre}"'
            )
            # FileResponse fija Content-Type en su constructor; se cambia
            # directamente en los headers (el .media_type ya no aplica).
            response.headers["content-type"] = "application/xml"
        return response


app.mount(
    "/exports",
    DescargasStaticFiles(directory=str(_exports_dir)),
    name="exports",
)


# ----------------------------------------------------------------------
# Endpoints base
# ----------------------------------------------------------------------
@app.get("/", tags=["Root"])
async def root():
    return {
        "app": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "env": settings.APP_ENV,
        "docs": "/docs" if not settings.IS_PRODUCTION else None,
    }


@app.get("/health", tags=["Health"])
async def health():
    """Health-check simple para Nginx / balanceadores / monitoreo."""
    return {"status": "ok", "env": settings.APP_ENV}