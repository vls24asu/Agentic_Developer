"""
Agent Backend — FastAPI application exposing the WeatherAgent over HTTP.

Endpoints:
  GET  /health        – liveness check
  POST /chat          – send a message, receive the agent's reply + updated history
  DELETE /chat        – clear the client-side history (returns empty history)
"""

import logging
import os
from contextlib import asynccontextmanager

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from agent import WeatherAgent

load_dotenv()
logging.basicConfig(level=logging.INFO, format="%(levelname)s | %(name)s | %(message)s")
log = logging.getLogger("agent_backend")

# ── App state ──────────────────────────────────────────────────────────────────

weather_agent: WeatherAgent | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global weather_agent
    log.info("Initializing WeatherAgent…")
    weather_agent = WeatherAgent()
    try:
        await weather_agent.initialize()
        log.info("WeatherAgent ready.")
    except Exception as exc:
        log.error("Failed to initialize agent: %s", exc)
        # Allow the app to start; /health will report degraded state
    yield
    if weather_agent is not None:
        await weather_agent.cleanup()
    log.info("WeatherAgent shut down.")


# ── FastAPI app ────────────────────────────────────────────────────────────────

app = FastAPI(
    title="Weather Agent API",
    description=(
        "LLM-powered weather assistant. "
        "Connects to the Weather MCP Server and exposes a simple chat interface."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get("CORS_ORIGINS", "*").split(","),
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


# ── Schemas ────────────────────────────────────────────────────────────────────

class Turn(BaseModel):
    role: str = Field(..., pattern="^(user|assistant)$")
    content: str


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    history: list[Turn] = Field(default_factory=list)


class ChatResponse(BaseModel):
    response: str
    history: list[Turn]


# ── Routes ─────────────────────────────────────────────────────────────────────

@app.get("/health", tags=["ops"])
async def health():
    ready = weather_agent is not None and weather_agent._agent is not None
    return {"status": "healthy" if ready else "degraded", "agent_ready": ready}


@app.post("/chat", response_model=ChatResponse, tags=["chat"])
async def chat(req: ChatRequest):
    if weather_agent is None or weather_agent._agent is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Agent is not ready. Check that the MCP server is running.",
        )

    try:
        history_dicts = [t.model_dump() for t in req.history]
        reply = await weather_agent.chat(req.message, history_dicts)
    except Exception as exc:
        log.exception("Agent error during chat")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Agent error: {exc}",
        )

    updated_history = list(req.history) + [
        Turn(role="user", content=req.message),
        Turn(role="assistant", content=reply),
    ]
    return ChatResponse(response=reply, history=updated_history)


@app.delete("/chat", tags=["chat"])
async def clear_chat():
    """Signals the client to clear its local history (server is stateless)."""
    return {"history": []}


# ── Dev entry point ────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=os.environ.get("BACKEND_HOST", "0.0.0.0"),
        port=int(os.environ.get("BACKEND_PORT", "8000")),
        reload=True,
    )
