/**
 * WeatherBot frontend
 *
 * Talks to the agent backend at BACKEND_URL.
 * Conversation history is maintained client-side and sent with each request
 * so the backend can stay stateless.
 */

const BACKEND_URL = "http://localhost:8000";

// ── State ─────────────────────────────────────────────────────────────────────
let history = [];   // [{role, content}, ...]
let busy    = false;

// ── DOM refs ──────────────────────────────────────────────────────────────────
const messagesEl  = document.getElementById("messages");
const msgInput    = document.getElementById("msgInput");
const sendBtn     = document.getElementById("sendBtn");
const newChatBtn  = document.getElementById("newChatBtn");
const clearBtn    = document.getElementById("clearBtn");
const statusDot   = document.getElementById("statusDot");
const statusText  = document.getElementById("statusText");
const welcomeCard = document.getElementById("welcomeCard");

// ── Health check ──────────────────────────────────────────────────────────────
async function checkHealth() {
  try {
    const res  = await fetch(`${BACKEND_URL}/health`);
    const data = await res.json();
    if (data.agent_ready) {
      setStatus("online", "Agent ready");
    } else {
      setStatus("offline", "Agent degraded");
    }
  } catch {
    setStatus("offline", "Backend offline");
  }
}

function setStatus(state, text) {
  statusDot.className  = `status-dot ${state}`;
  statusText.textContent = text;
}

// ── Send message ──────────────────────────────────────────────────────────────
async function send(text) {
  text = text.trim();
  if (!text || busy) return;

  busy = true;
  sendBtn.disabled = true;
  hideWelcome();

  appendMessage("user", text);

  const typingEl = appendTyping();

  try {
    const res = await fetch(`${BACKEND_URL}/chat`, {
      method:  "POST",
      headers: { "Content-Type": "application/json" },
      body:    JSON.stringify({ message: text, history }),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    const data = await res.json();
    history = data.history;          // backend returns updated history

    typingEl.remove();
    appendMessage("bot", data.response);

  } catch (err) {
    typingEl.remove();
    showToast(`Error: ${err.message}`);
    appendMessage("bot", `Sorry, I ran into an error: _${err.message}_\n\nPlease check that both the MCP server and agent backend are running.`);
  } finally {
    busy = false;
    updateSendBtn();
  }
}

// ── DOM helpers ───────────────────────────────────────────────────────────────
function appendMessage(role, content) {
  const wrap = document.createElement("div");
  wrap.className = `message ${role}`;

  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = role === "user" ? "🧑" : "⛅";

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.innerHTML = renderMarkdown(content);

  wrap.appendChild(avatar);
  wrap.appendChild(bubble);
  messagesEl.appendChild(wrap);
  scrollToBottom();
  return wrap;
}

function appendTyping() {
  const wrap = document.createElement("div");
  wrap.className = "message bot";

  const avatar = document.createElement("div");
  avatar.className = "avatar";
  avatar.textContent = "⛅";

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.innerHTML = `<div class="typing-indicator">
    <span></span><span></span><span></span>
  </div>`;

  wrap.appendChild(avatar);
  wrap.appendChild(bubble);
  messagesEl.appendChild(wrap);
  scrollToBottom();
  return wrap;
}

function hideWelcome() {
  if (welcomeCard) welcomeCard.style.display = "none";
}

function scrollToBottom() {
  messagesEl.scrollTop = messagesEl.scrollHeight;
}

function showToast(msg) {
  const existing = document.querySelector(".toast");
  if (existing) existing.remove();

  const toast = document.createElement("div");
  toast.className = "toast";
  toast.textContent = msg;
  document.body.appendChild(toast);
  setTimeout(() => toast.remove(), 4000);
}

// ── Very light Markdown renderer (bold, italic, code, headings, lists) ────────
function renderMarkdown(text) {
  let html = escapeHtml(text);

  // Headings
  html = html.replace(/^### (.+)$/gm, "<h3>$1</h3>");
  html = html.replace(/^## (.+)$/gm, "<h3>$1</h3>");

  // Bold / italic
  html = html.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/\*(.+?)\*/g,     "<em>$1</em>");
  html = html.replace(/_(.+?)_/g,       "<em>$1</em>");

  // Inline code
  html = html.replace(/`([^`]+)`/g, "<code>$1</code>");

  // Bullet lists (lines starting with - or •)
  html = html.replace(/^[-•] (.+)$/gm, "<li>$1</li>");
  html = html.replace(/(<li>.*<\/li>(\n|$))+/gs, (m) => `<ul>${m}</ul>`);

  // Numbered lists
  html = html.replace(/^\d+\. (.+)$/gm, "<li>$1</li>");

  // Line breaks → paragraphs
  const blocks = html.split(/\n{2,}/);
  html = blocks
    .map((b) => {
      b = b.trim();
      if (!b) return "";
      if (/^<(h[1-6]|ul|ol|li)/.test(b)) return b;
      return `<p>${b.replace(/\n/g, "<br>")}</p>`;
    })
    .join("\n");

  return html;
}

function escapeHtml(s) {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// ── Input handling ─────────────────────────────────────────────────────────────
function updateSendBtn() {
  sendBtn.disabled = busy || msgInput.value.trim().length === 0;
}

msgInput.addEventListener("input", () => {
  // Auto-resize textarea
  msgInput.style.height = "auto";
  msgInput.style.height = Math.min(msgInput.scrollHeight, 160) + "px";
  updateSendBtn();
});

msgInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    if (!sendBtn.disabled) {
      const text = msgInput.value;
      msgInput.value = "";
      msgInput.style.height = "auto";
      updateSendBtn();
      send(text);
    }
  }
});

sendBtn.addEventListener("click", () => {
  const text = msgInput.value;
  msgInput.value = "";
  msgInput.style.height = "auto";
  updateSendBtn();
  send(text);
});

// ── Suggestion chips ───────────────────────────────────────────────────────────
document.querySelectorAll(".chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    const prompt = chip.dataset.prompt;
    if (prompt && !busy) send(prompt);
  });
});

// ── New chat / clear ───────────────────────────────────────────────────────────
function resetChat() {
  history = [];
  messagesEl.innerHTML = "";
  if (welcomeCard) {
    welcomeCard.style.display = "";
    messagesEl.appendChild(welcomeCard);
  }
  msgInput.value = "";
  msgInput.style.height = "auto";
  updateSendBtn();
}

newChatBtn.addEventListener("click", resetChat);
clearBtn.addEventListener("click", resetChat);

// ── Boot ───────────────────────────────────────────────────────────────────────
checkHealth();
setInterval(checkHealth, 30_000);   // re-check every 30 s
msgInput.focus();
