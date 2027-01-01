import time
import uuid
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from google.adk.agents import LlmAgent
from google.adk.runners import Runner
from google.adk.sessions import InMemorySessionService
from google.genai import types

from app.config import GEMINI_API_KEY, GEMINI_MODEL, MAPS_BROWSER_KEY

APP_NAME = "beaconroute"
STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="BeaconRoute", version="0.1.0")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

session_service = InMemorySessionService()

smoke_agent = LlmAgent(
    name="triage_smoke_agent",
    model=GEMINI_MODEL,
    instruction=(
        "You are BeaconRoute's emergency logistics triage agent. "
        "Given a brief crisis report, return a concise 2-sentence logistics summary "
        "naming the hazard type, urgency (Low/Medium/High/Critical), and vehicle type needed. "
        "Never give medical advice."
    ),
)

smoke_runner = Runner(
    agent=smoke_agent,
    app_name=APP_NAME,
    session_service=session_service,
)


class SmokeTestRequest(BaseModel):
    report: str = "Flash flood on Hope Road near Kingston, utility pole leaning, two sedans stuck."


@app.get("/")
async def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/health")
async def health():
    return {
        "status": "ok",
        "app": APP_NAME,
        "model": GEMINI_MODEL,
        "gemini_key_configured": bool(GEMINI_API_KEY),
        "maps_key_configured": bool(MAPS_BROWSER_KEY),
    }


@app.get("/api/public-config")
async def public_config():
    return {"maps_browser_key": MAPS_BROWSER_KEY, "model": GEMINI_MODEL}


@app.post("/api/smoke-test")
async def smoke_test(payload: SmokeTestRequest):
    if not GEMINI_API_KEY:
        raise HTTPException(status_code=500, detail="GEMINI_API_KEY is not configured.")

    t0 = time.perf_counter()
    session_id = f"smoke-{uuid.uuid4().hex[:8]}"
    user_id = "judge-smoke"

    await session_service.create_session(
        app_name=APP_NAME, user_id=user_id, session_id=session_id
    )
    content = types.Content(role="user", parts=[types.Part(text=payload.report)])

    final_text = ""
    async for event in smoke_runner.run_async(
        user_id=user_id, session_id=session_id, new_message=content
    ):
        if event.is_final_response() and event.content and event.content.parts:
            final_text = "".join(
                p.text for p in event.content.parts if getattr(p, "text", None)
            )

    return {
        "model": GEMINI_MODEL,
        "latency_ms": round((time.perf_counter() - t0) * 1000),
        "triage_summary": final_text,
    }
