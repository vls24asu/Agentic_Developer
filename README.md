# WeatherBot — Agentic Weather Web App

A full-stack, agent-driven application that lets users ask natural-language weather questions.
The system is composed of three independent services:

| Service | Technology | Port |
|---|---|---|
| **MCP Server** | Python · `mcp` · Open-Meteo API | 8001 |
| **Agent Backend** | Python · FastAPI · LangChain · Claude | 8000 |
| **Frontend** | HTML / CSS / Vanilla JS | 3000 (Docker) or file:// |

---

## Architecture

```
Browser (chat UI)
      │  HTTP POST /chat
      ▼
Agent Backend  ──── LangChain ReAct agent (Claude)
      │                        │  tool calls
      │                        ▼
      │              MCP Server (SSE transport)
      │                        │
      │                        ▼
      │                 Open-Meteo API  (free, no key)
      │
      └─────────────────────────────────────────────►  User reply
```

### MCP Server
Implements the [Model Context Protocol](https://modelcontextprotocol.io/) over **Server-Sent Events (SSE)**
and exposes four tools that wrap the [Open-Meteo](https://open-meteo.com/) weather API:

| Tool | Description |
|---|---|
| `get_current_weather` | Current conditions — temp, humidity, wind, pressure |
| `get_weather_forecast` | Daily forecast 1–16 days ahead |
| `compare_weather` | Side-by-side comparison of two locations |
| `get_astronomy_info` | Sunrise, sunset, daylight & sunshine hours |

Open-Meteo is **completely free** and requires no API key.

### Agent Backend
A FastAPI application that:
1. Connects to the MCP server via `langchain-mcp-adapters`.
2. Exposes the four tools to a **LangGraph ReAct agent** powered by Claude.
3. Provides a single `POST /chat` endpoint consumed by the frontend.
4. Stays stateless — conversation history is managed client-side and sent per request.

### Frontend
A zero-dependency chat UI (HTML + CSS + Vanilla JS) with:
- Real-time agent status indicator
- Suggestion chips for quick demos
- Markdown rendering for formatted responses
- Auto-resizing input and typing animation

---

## Prerequisites

| Requirement | Version |
|---|---|
| Python | ≥ 3.12 |
| pip | latest |
| Anthropic API key | [console.anthropic.com](https://console.anthropic.com) |
| Docker + Compose (optional) | ≥ 24 |

---

## Quick Start — Local Development (no Docker)

### 1 — Clone and configure environment

```bash
git clone <repo-url>
cd weatherbot

cp .env.example .env
# Open .env and set ANTHROPIC_API_KEY=sk-ant-...
```

### 2 — Start the MCP Server

```bash
cd mcp_server
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python server.py
# Listening on http://0.0.0.0:8001
```

### 3 — Start the Agent Backend (new terminal)

```bash
cd agent_backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Copy root .env or export variables:
export ANTHROPIC_API_KEY=sk-ant-...
export MCP_SERVER_URL=http://localhost:8001/sse

python main.py
# API docs at http://localhost:8000/docs
```

### 4 — Open the Frontend

Open `frontend/index.html` directly in your browser — no build step required.

> The frontend points to `http://localhost:8000` by default.
> To change the backend URL, edit the `BACKEND_URL` constant at the top of `frontend/app.js`.

---

## Quick Start — Docker Compose

```bash
cp .env.example .env
# Set ANTHROPIC_API_KEY in .env

docker compose up --build
```

| URL | Description |
|---|---|
| http://localhost:3000 | Frontend chat UI |
| http://localhost:8000/docs | Agent backend Swagger UI |
| http://localhost:8001 | MCP server |

To stop:
```bash
docker compose down
```

---

## Environment Variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `ANTHROPIC_API_KEY` | **Yes** | — | Anthropic API key |
| `ANTHROPIC_MODEL` | No | `claude-sonnet-4-6` | Claude model ID |
| `MCP_SERVER_URL` | No | `http://localhost:8001/sse` | MCP server SSE endpoint |
| `MCP_PORT` | No | `8001` | Port for the MCP server |
| `BACKEND_PORT` | No | `8000` | Port for the agent backend |
| `CORS_ORIGINS` | No | `*` | Comma-separated allowed CORS origins |

---

## Project Structure

```
weatherbot/
│
├── mcp_server/              # MCP Server — Open-Meteo wrapper
│   ├── server.py            # FastMCP app with 4 weather tools
│   ├── requirements.txt
│   └── Dockerfile
│
├── agent_backend/           # LLM Agent — FastAPI + LangChain
│   ├── agent.py             # WeatherAgent class (LangGraph ReAct)
│   ├── main.py              # FastAPI app, /chat and /health endpoints
│   ├── requirements.txt
│   └── Dockerfile
│
├── frontend/                # Static web UI
│   ├── index.html
│   ├── styles.css
│   └── app.js
│
├── docker-compose.yml       # Orchestrates all three services
├── nginx.conf               # Nginx config for the frontend container
├── .env.example             # Environment variable template
└── README.md
```

---

## API Reference

### `POST /chat`
Send a message and receive the agent's reply.

**Request**
```json
{
  "message": "What's the weather in Tokyo?",
  "history": []
}
```

**Response**
```json
{
  "response": "Current weather in Tokyo, Kanto, Japan:\n- **Temperature:** 22°C / 71.6°F ...",
  "history": [
    {"role": "user",      "content": "What's the weather in Tokyo?"},
    {"role": "assistant", "content": "Current weather in Tokyo ..."}
  ]
}
```

Pass the returned `history` array back on subsequent requests to maintain conversation context.

### `GET /health`
```json
{"status": "healthy", "agent_ready": true}
```

---

## Deployment Overview

### Docker / Kubernetes
The three services are fully containerised. For Kubernetes:
1. Build and push each image to a container registry.
2. Create a `Deployment` + `Service` for each: `mcp-server`, `agent-backend`, `frontend`.
3. Use a `ConfigMap` for non-secret env vars and a `Secret` for `ANTHROPIC_API_KEY`.
4. Expose the frontend via an `Ingress` with TLS termination.

### Serverless (agent backend)
The agent backend can run on **AWS Lambda** (via Mangum adapter) or **Google Cloud Run**.
The MCP server must be a long-running process (SSE requires persistent HTTP connections),
so it is best deployed as a **Cloud Run** service or a small VM/container.

### Security Considerations
- `ANTHROPIC_API_KEY` must never be committed to version control — use `.env` locally and secrets managers in production.
- The MCP server only calls the public Open-Meteo API; it holds no user data.
- Set `CORS_ORIGINS` to your frontend domain in production instead of `*`.

---

## Documentation Philosophy

- Each module has a top-level docstring explaining its role and key design decisions.
- Tool definitions in the MCP server carry full docstrings — these are read by the LLM at
  runtime and directly affect tool-calling quality, so they are treated as code, not comments.
- The `SYSTEM_PROMPT` in `agent.py` is the primary prompt-engineering surface; it is version-
  controlled and should be reviewed alongside any change to tools or response format.
- For onboarding a new developer, the sequence is: README → architecture diagram above →
  `mcp_server/server.py` (tools) → `agent_backend/agent.py` (LLM wiring) → `frontend/app.js`.

---

## License

MIT
