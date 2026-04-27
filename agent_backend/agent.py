"""
WeatherAgent — LangChain ReAct agent backed by Claude and the Weather MCP Server.

The agent is long-lived (initialized once at app startup) and handles concurrent
requests via an asyncio lock. Conversation history is passed in per-request so
the server itself remains stateless.
"""

import asyncio
import os
from typing import Any

from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.prebuilt import create_react_agent

SYSTEM_PROMPT = """You are WeatherBot, a knowledgeable and friendly AI weather assistant
with access to real-time global weather data.

You have four tools available:
  • get_current_weather   – current conditions (temp, humidity, wind, pressure)
  • get_weather_forecast  – daily forecast up to 16 days ahead
  • compare_weather       – side-by-side comparison of two locations
  • get_astronomy_info    – sunrise, sunset, and daylight hours

Guidelines:
- Always call a tool to get real data; never fabricate weather figures.
- Report temperatures in BOTH Celsius and Fahrenheit.
- After giving raw data, add a short practical tip (e.g. "bring an umbrella",
  "perfect for a run", "dress in layers").
- For forecasts, briefly summarise the week-ahead trend before the daily breakdown.
- Keep responses concise but complete; use bullet points or short paragraphs.
- If a location is ambiguous, pick the most likely interpretation and state it.
"""


class WeatherAgent:
    """Manages the MCP client connection and LangGraph ReAct agent lifecycle."""

    def __init__(self) -> None:
        self._mcp_url: str = os.environ.get("MCP_SERVER_URL", "http://localhost:8001/sse")
        self._model: str = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-4-6")
        self._client: MultiServerMCPClient | None = None
        self._agent: Any = None
        self._lock = asyncio.Lock()

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    async def initialize(self) -> None:
        """Connect to the MCP server and build the agent. Called once at startup."""
        self._client = MultiServerMCPClient(
            {
                "weather": {
                    "url": self._mcp_url,
                    "transport": "sse",
                }
            }
        )
        await self._client.__aenter__()

        tools = self._client.get_tools()
        if not tools:
            raise RuntimeError(
                f"No tools returned from MCP server at {self._mcp_url}. "
                "Make sure the MCP server is running before starting the backend."
            )

        llm = ChatAnthropic(
            model=self._model,
            anthropic_api_key=os.environ["ANTHROPIC_API_KEY"],
            temperature=0.4,
            max_tokens=2048,
        )

        self._agent = create_react_agent(llm, tools, state_modifier=SYSTEM_PROMPT)

    async def cleanup(self) -> None:
        """Disconnect from the MCP server. Called at app shutdown."""
        if self._client is not None:
            await self._client.__aexit__(None, None, None)

    # ── Inference ──────────────────────────────────────────────────────────────

    async def chat(self, message: str, history: list[dict]) -> str:
        """
        Run one conversational turn.

        Args:
            message: The user's latest message.
            history: Prior turns as [{"role": "user"|"assistant", "content": "..."}].

        Returns:
            The assistant's reply as a plain string.
        """
        if self._agent is None:
            raise RuntimeError("Agent not initialized. Call initialize() first.")

        # Rebuild message list from history + new user turn
        lc_messages = []
        for turn in history:
            role = turn.get("role", "")
            content = turn.get("content", "")
            if role == "user":
                lc_messages.append(HumanMessage(content=content))
            elif role == "assistant":
                lc_messages.append(AIMessage(content=content))

        lc_messages.append(HumanMessage(content=message))

        # Serialize concurrent requests; the MCP SSE connection is not thread-safe
        async with self._lock:
            result = await self._agent.ainvoke({"messages": lc_messages})

        # Last message in the output is always the final AI response
        return result["messages"][-1].content
