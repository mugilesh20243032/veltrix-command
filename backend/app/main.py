import os
import logging
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from sqlmodel import SQLModel, create_engine, Session

from backend.app.config import settings, cors_origin_list, validate_security_settings
from backend.app.api.routes import (
    agents_router, tasks_router, events_router, system_router,
    conversations_router, council_router, reports_router, voice_router, memory_router,
    search_router, research_router, documents_router, knowledge_router
)
from backend.app.telemetry.websocket import telemetry_ws_router
from backend.app.api.evaluations import evaluations_router
from backend.app.api.failure_patterns import patterns_router
from backend.app.api.reflections import reflections_router
from backend.app.api.proposals import proposals_router
from backend.app.api.governance import governance_router
from backend.app.api.implementations import implementations_router
from backend.app.api.insights import insights_router
from backend.app.api.auth import auth_router
from backend.app.api.runs import runs_router, runs_ws_router
from backend.app.security.dependencies import auth_gate, require_admin
from backend.app.agents.registry import global_agent_registry
from backend.app.agents.background_scheduler import global_background_scheduler
from backend.app.recovery.phoenix_engine import global_atlas_monitor
from backend.app.events.bus import global_event_bus

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger("backend.app")

connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, echo=False, connect_args=connect_args)

def get_db_session():
    return Session(engine)

@asynccontextmanager
async def lifespan(app: FastAPI):
    validate_security_settings(settings)
    logger.info(f"Initializing {settings.PRODUCT_NAME} Backend Services... (AUTH_MODE={settings.AUTH_MODE})")
    
    SQLModel.metadata.create_all(engine)
    from backend.app.models.schema_upgrade import upgrade_schema
    upgrade_schema(engine)
    logger.info("Database tables initialized successfully.")
    
    # Initialize P1.8 isolated persistence tables via versioned migrations
    try:
        from backend.app.persistence.migrator import run_p18_migrations
        run_p18_migrations(settings.DATABASE_URL)
        logger.info("P1.8 persistent trajectory & outbox schema verified.")
    except Exception as e:
        logger.warning(f"P1.8 persistence migration deferred: {e}")
    
    with Session(engine) as session:
        global_agent_registry.load_definitions()
        global_agent_registry.sync_to_db(session)
        try:
            from backend.app.knowledge.graph import global_knowledge_graph
            count = global_knowledge_graph.sync_registry(session, global_agent_registry.definitions)
            logger.info("Knowledge graph: %d registry relations synchronized in PostgreSQL.", count)
        except Exception as e:
            logger.warning(f"Knowledge graph synchronization deferred: {e}")
    logger.info("Declarative agent definitions synchronized with the database.")

    global_event_bus.subscribe("*", global_atlas_monitor.on_event)
    logger.info("Atlas Operations Monitor subscribed to central EventBus.")

    # Start 24/7 Autonomous Background Agent Scheduler Loop
    await global_background_scheduler.start(get_db_session)
    logger.info("24/7 Autonomous Background Agent Loop initialized.")

    # Initialize the voice service; warm Kokoro in the background so the first reply is not slow
    try:
        from backend.app.voice.tts_service import global_tts_service
        if (settings.TTS_ENGINE or "").lower() == "kokoro":
            import asyncio
            from backend.app.voice.kokoro_engine import global_kokoro_engine
            asyncio.get_running_loop().run_in_executor(None, global_kokoro_engine.warmup)
            logger.info("🎙️ Kokoro-82M warm-up started in the background (TTS_ENGINE=kokoro).")
        else:
            logger.info(f"🎙️ TTS engine: {settings.TTS_ENGINE}.")
    except Exception as tts_err:
        logger.warning(f"Voice service notice: {tts_err}")

    yield

    await global_background_scheduler.stop()
    try:
        from backend.app.persistence.service import global_trajectory_persistence
        global_trajectory_persistence.flush(timeout=5.0)
        logger.info("P1.8 persistence queue cleanly flushed on shutdown.")
    except Exception as e:
        logger.warning(f"Persistence flush on shutdown notice: {e}")
    logger.info(f"Shutting down {settings.PRODUCT_NAME} Backend Services...")

app = FastAPI(
    title=settings.PRODUCT_NAME,
    description=settings.PRODUCT_TAGLINE,
    version=settings.VERSION,
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origin_list(settings),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount API Routers
app.include_router(system_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(agents_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(tasks_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(events_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(conversations_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(council_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(reports_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(voice_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(memory_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(search_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(research_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(documents_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(knowledge_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(evaluations_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate), Depends(require_admin)])
app.include_router(patterns_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate), Depends(require_admin)])
app.include_router(reflections_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate), Depends(require_admin)])
app.include_router(proposals_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate), Depends(require_admin)])
app.include_router(governance_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate), Depends(require_admin)])
app.include_router(implementations_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate), Depends(require_admin)])
app.include_router(insights_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(auth_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(runs_router, prefix=settings.API_PREFIX, dependencies=[Depends(auth_gate)])
app.include_router(runs_ws_router, dependencies=[Depends(auth_gate)])
app.include_router(telemetry_ws_router, dependencies=[Depends(auth_gate)])

# Mount React Command Console SPA
frontend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "frontend"))
if os.path.exists(frontend_dir):
    app.mount("/console", StaticFiles(directory=frontend_dir, html=True), name="console")

@app.get("/")
def root():
    if os.path.exists(frontend_dir):
        return FileResponse(os.path.join(frontend_dir, "index.html"))
    return {
        "title": settings.PRODUCT_NAME,
        "product": settings.PRODUCT_DISPLAY_NAME,
        "tagline": settings.PRODUCT_TAGLINE,
        "version": settings.VERSION,
        "status": "OPERATIONAL",
        "docs_url": "/docs"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app.main:app", host="0.0.0.0", port=8000, reload=True)
