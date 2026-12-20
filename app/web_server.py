"""Local FastAPI web companion server bound strictly to 127.0.0.1 for COSSITO AI."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response
from pydantic import BaseModel

from app.startup import AppContext, build_app_context
from config.settings import AVAILABLE_MODELS, AVAILABLE_PROVIDERS, GEMINI_MODELS
from core.personality import PERSONALITY_MODES
from language.language_manager import LanguageManager
from voice.speech_synthesis import ENGLISH_VOICES, clean_text_for_speech, speed_to_edge_rate

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765


class ChatRequest(BaseModel):
    """Payload for sending a chat or command message through Orchestrator."""

    message: str
    conversation_id: int | None = None
    private_session: bool = False


class TTSRequest(BaseModel):
    """Payload for English Edge TTS synthesis in the Local Web Companion."""

    text: str
    voice: str = "en-US-AriaNeural"
    speed: float = 1.0


class ConfigUpdateRequest(BaseModel):
    """Non-secret configuration updates from the web companion."""

    ai_provider: str | None = None
    ai_model: str | None = None
    gemini_model: str | None = None
    personality_mode: str | None = None
    language: str | None = None
    privacy_mode: bool | None = None
    voice_name_en: str | None = None
    voice_speed: float | None = None
    auto_tts_reply: bool | None = None


class ApiKeyRequest(BaseModel):
    """Secret API key payload (stored strictly in Windows Credential Manager, never logged)."""

    provider: str
    api_key: str


def create_web_app(ctx: AppContext) -> FastAPI:
    """Create a FastAPI application backed by the real COSSITO AppContext."""
    app = FastAPI(title="COSSITO AI Local Companion", version="1.0.0")

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        return _WEB_COMPANION_HTML

    @app.get("/api/status")
    def get_status() -> dict[str, object]:
        cfg = ctx.config_manager.config
        active_provider = cfg.ai_provider
        active_model = cfg.gemini_model if active_provider == "gemini" else cfg.ai_model
        active_key = ctx.secret_manager.get_active_key_status(active_provider)
        openai_key = ctx.secret_manager.get_openai_key_status()
        gemini_key = ctx.secret_manager.get_gemini_key_status()
        snap = ctx.system_monitor.get_snapshot()
        greeting, _unused_sub = LanguageManager.get_greeting(
            "en", datetime.now().hour, cfg.user_name
        )
        subtitle = "I'm Cossito, your English voice & text AI companion. Ready when you are."
        return {
            "app": "COSSITO AI",
            "greeting": greeting,
            "subtitle": subtitle,
            "user_name": cfg.user_name,
            "provider": active_provider,
            "model": active_model,
            "openai_model": cfg.ai_model,
            "gemini_model": cfg.gemini_model,
            "providers": [{"key": k, "label": lbl} for k, lbl in AVAILABLE_PROVIDERS],
            "openai_models": AVAILABLE_MODELS,
            "gemini_models": GEMINI_MODELS,
            "personality_mode": cfg.personality_mode,
            "language": "en",
            "privacy_mode": cfg.privacy_mode,
            "voice_name_en": cfg.voice_name_en,
            "voice_speed": cfg.voice_speed,
            "auto_tts_reply": cfg.auto_tts_reply,
            "english_voices": [{"id": vid, "label": vlabel} for vid, vlabel in ENGLISH_VOICES],
            "emergency_locked": ctx.permission_manager.emergency_locked,
            "api_key": {
                "configured": active_key.configured,
                "source": active_key.source,
                "masked_preview": active_key.masked_preview,
            },
            "keys": {
                "openai": asdict(openai_key),
                "gemini": asdict(gemini_key),
            },
            "modes": [
                {"key": k, "label": m.label, "description": m.description}
                for k, m in PERSONALITY_MODES.items()
            ],
            "system": asdict(snap),
        }

    @app.post("/api/config")
    def update_config(req: ConfigUpdateRequest) -> dict[str, object]:
        updates: dict[str, object] = {}
        if req.ai_provider is not None:
            updates["ai_provider"] = req.ai_provider
        if req.ai_model is not None:
            updates["ai_model"] = req.ai_model
        if req.gemini_model is not None:
            updates["gemini_model"] = req.gemini_model
        if req.personality_mode is not None:
            updates["personality_mode"] = req.personality_mode
        if req.language is not None:
            updates["language"] = req.language
        if req.privacy_mode is not None:
            updates["privacy_mode"] = req.privacy_mode
        if req.voice_name_en is not None:
            updates["voice_name_en"] = req.voice_name_en
        if req.voice_speed is not None:
            updates["voice_speed"] = req.voice_speed
        if req.auto_tts_reply is not None:
            updates["auto_tts_reply"] = req.auto_tts_reply
        if updates:
            ctx.config_manager.update(**updates)
        cfg = ctx.config_manager.config
        return {
            "ok": True,
            "provider": cfg.ai_provider,
            "model": cfg.gemini_model if cfg.ai_provider == "gemini" else cfg.ai_model,
            "personality_mode": cfg.personality_mode,
            "language": cfg.language,
            "privacy_mode": cfg.privacy_mode,
            "voice_name_en": cfg.voice_name_en,
            "voice_speed": cfg.voice_speed,
            "auto_tts_reply": cfg.auto_tts_reply,
        }

    @app.post("/api/tts")
    async def synthesize_speech(req: TTSRequest) -> Response:
        """Synthesize natural English speech via Edge TTS and stream MP3 back to the browser."""
        spoken = clean_text_for_speech(req.text)
        if not spoken:
            return Response(content=b"Empty text", status_code=400, media_type="text/plain")
        allowed_voices = {v[0] for v in ENGLISH_VOICES}
        voice = req.voice if req.voice in allowed_voices else "en-US-AriaNeural"
        rate = speed_to_edge_rate(req.speed)
        try:
            import edge_tts

            communicate = edge_tts.Communicate(text=spoken, voice=voice, rate=rate)
            chunks: list[bytes] = []
            async for msg in communicate.stream():
                if msg.get("type") == "audio":
                    chunks.append(msg["data"])
            audio = b"".join(chunks)
            if not audio:
                return Response(content=b"No audio returned", status_code=502, media_type="text/plain")
            return Response(content=audio, media_type="audio/mpeg")
        except Exception as exc:
            return Response(content=str(exc).encode("utf-8"), status_code=502, media_type="text/plain")

    @app.post("/api/keys")
    def save_api_key(req: ApiKeyRequest) -> dict[str, object]:
        prov = req.provider.strip().lower()
        if prov not in ("openai", "gemini"):
            return {"ok": False, "message": "Unsupported provider."}
        try:
            if prov == "gemini":
                ctx.secret_manager.set_gemini_api_key(req.api_key)
                ctx.config_manager.update(ai_provider="gemini")
                status = ctx.secret_manager.get_gemini_key_status()
            else:
                ctx.secret_manager.set_openai_api_key(req.api_key)
                ctx.config_manager.update(ai_provider="openai")
                status = ctx.secret_manager.get_openai_key_status()
            ctx.db.log_activity(
                "Security",
                f"Saved {prov.title()} API key",
                "completed",
                "Stored in Windows Credential Manager via Local Companion",
            )
            return {
                "ok": True,
                "provider": prov,
                "masked_preview": status.masked_preview,
                "source": status.source,
                "message": f"{prov.title()} API key saved securely and selected as active provider.",
            }
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    @app.delete("/api/keys/{provider}")
    def delete_api_key(provider: str) -> dict[str, object]:
        prov = provider.strip().lower()
        if prov == "gemini":
            removed = ctx.secret_manager.delete_gemini_api_key()
        elif prov == "openai":
            removed = ctx.secret_manager.delete_openai_api_key()
        else:
            return {"ok": False, "message": "Unsupported provider."}
        if removed:
            ctx.db.log_activity("Security", f"Removed {prov.title()} API key", "completed", "")
        return {"ok": True, "removed": removed}

    @app.post("/api/test-connection")
    def test_connection() -> dict[str, object]:
        cfg = ctx.config_manager.config
        prov = cfg.ai_provider
        model = cfg.gemini_model if prov == "gemini" else cfg.ai_model
        ok, msg = ctx.ai_engine.test_connection(model=model, provider=prov)
        ctx.db.log_activity(
            "AI Connection",
            f"{prov.title()} API connection test",
            "completed" if ok else "failed",
            msg[:120],
        )
        return {"ok": ok, "provider": prov, "model": model, "message": msg}

    @app.post("/api/emergency-stop")
    def toggle_emergency_stop() -> dict[str, object]:
        if ctx.permission_manager.emergency_locked:
            ctx.permission_manager.clear_emergency_stop()
        else:
            ctx.permission_manager.engage_emergency_stop()
        return {
            "ok": True,
            "emergency_locked": ctx.permission_manager.emergency_locked,
        }

    @app.get("/api/conversations")
    def list_conversations() -> dict[str, object]:
        convs = ctx.db.list_conversations(limit=30)
        return {"conversations": [asdict(c) for c in convs]}

    @app.get("/api/conversations/{conversation_id}/messages")
    def get_conversation_messages(conversation_id: int) -> dict[str, object]:
        msgs = ctx.db.get_messages(conversation_id, limit=100)
        return {"messages": [asdict(m) for m in msgs]}

    @app.get("/api/activity")
    def list_activity() -> dict[str, object]:
        logs = ctx.db.list_activity_logs(limit=25)
        return {"activity": [asdict(entry) for entry in logs]}

    @app.get("/api/tasks")
    def list_tasks() -> dict[str, object]:
        personal = ctx.db.list_personal_tasks()
        reminders = ctx.db.list_reminders()
        exec_tasks = ctx.db.list_tasks(limit=15)
        return {
            "personal_tasks": [asdict(t) for t in personal],
            "reminders": [asdict(r) for r in reminders],
            "execution_tasks": [asdict(e) for e in exec_tasks],
        }

    @app.post("/api/chat")
    def post_chat(req: ChatRequest) -> dict[str, object]:
        # Moderate/high-risk autonomous actions require explicit desktop confirmation
        reply = ctx.orchestrator.handle_user_message(
            req.message,
            conversation_id=req.conversation_id,
            private_session=req.private_session,
            approval_callback=lambda _step: False,
        )
        res = reply.ai_result
        return {
            "ok": res.ok,
            "conversation_id": reply.conversation_id,
            "persisted": reply.persisted,
            "text": res.text,
            "model": res.model,
            "cancelled": res.cancelled,
            "error_code": res.error_code,
            "error_message": res.error_message,
        }

    return app


def run_web_server(
    project_root: Path | None = None,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
) -> None:
    """Initialize AppContext and serve the local COSSITO AI companion on http://127.0.0.1:port."""
    ctx = build_app_context(project_root=project_root)
    app = create_web_app(ctx)
    ctx.db.log_activity(
        category="Web Service",
        action="Started local web companion",
        status="completed",
        details=f"http://{host}:{port}",
    )
    uvicorn.run(app, host=host, port=port, log_level="info")


_WEB_COMPANION_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>COSSITO AI — Local Companion</title>
  <style>
    :root {
      --bg: #080C17;
      --panel: #11192E;
      --card: #151F38;
      --input: #0D1426;
      --border: #243252;
      --text: #EDF2F7;
      --muted: #94A3B8;
      --accent: #4F7CFF;
      --purple: #7C5CFF;
      --ok: #10B981;
      --warn: #F59E0B;
      --danger: #EF4444;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: "Segoe UI", "Nirmala UI", sans-serif;
      min-height: 100vh;
      display: flex;
      flex-direction: column;
    }
    header {
      background: #0C1222;
      border-bottom: 1px solid var(--border);
      padding: 14px 24px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      flex-wrap: wrap;
    }
    .brand { display: flex; align-items: center; gap: 12px; }
    .orb {
      width: 34px; height: 34px; border-radius: 50%;
      background: linear-gradient(135deg, var(--accent), var(--purple));
      box-shadow: 0 0 18px rgba(79, 124, 255, 0.55);
    }
    .badge {
      padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600;
      border: 1px solid var(--border); background: var(--card); color: var(--muted);
    }
    .badge.ok { color: var(--ok); border-color: #165B4A; background: #0F2E27; }
    .badge.warn { color: var(--warn); border-color: #664917; background: #2E220F; }
    main {
      max-width: 1220px; width: 100%; margin: 0 auto; padding: 20px;
      display: grid; grid-template-columns: 1.6fr 1fr; gap: 18px; flex: 1;
    }
    @media (max-width: 900px) { main { grid-template-columns: 1fr; } }
    .card {
      background: var(--card); border: 1px solid var(--border);
      border-radius: 14px; padding: 18px; display: flex; flex-direction: column; gap: 12px;
    }
    h1 { margin: 0; font-size: 20px; }
    h2 { margin: 0; font-size: 15px; }
    .muted { color: var(--muted); font-size: 13px; }
    .controls { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
    select, input, textarea, button {
      font-family: inherit; font-size: 13px; color: var(--text);
      border-radius: 9px; border: 1px solid var(--border); background: var(--input); padding: 8px 12px;
    }
    button { background: #1A2744; cursor: pointer; font-weight: 500; }
    button.primary { background: var(--accent); border-color: var(--accent); color: #fff; font-weight: 600; }
    button.danger { background: #3B1820; border-color: #7F1D1D; color: #FCA5A5; font-weight: 600; }
    .chat-box {
      flex: 1; min-height: 320px; max-height: 460px; overflow-y: auto;
      display: flex; flex-direction: column; gap: 10px; padding-right: 4px;
    }
    .bubble {
      padding: 12px 14px; border-radius: 12px; border: 1px solid var(--border);
      background: var(--panel); white-space: pre-wrap; line-height: 1.48;
    }
    .bubble.user { background: #1B2A52; border-color: var(--accent); align-self: flex-end; max-width: 85%; }
    .bubble.assistant { align-self: flex-start; max-width: 92%; }
    .bubble.err { background: #2A141B; border-color: var(--danger); }
    .composer { display: flex; gap: 10px; }
    .composer input { flex: 1; }
    .metric-row { display: flex; justify-content: space-between; font-size: 13px; margin-bottom: 4px; }
    .bar { height: 7px; border-radius: 4px; background: var(--input); border: 1px solid var(--border); overflow: hidden; margin-bottom: 8px; }
    .bar > div { height: 100%; background: var(--accent); }
    .list-item { padding: 8px 10px; border-radius: 8px; background: var(--panel); border: 1px solid var(--border); font-size: 12.5px; }
  </style>
</head>
<body>
  <header>
    <div class="brand">
      <div class="orb"></div>
      <div>
        <strong>COSSITO AI</strong>
        <div class="muted" id="top-sub">Local Companion · http://127.0.0.1</div>
      </div>
    </div>
    <div class="controls">
      <span id="api-badge" class="badge">Checking...</span>
      <span id="lock-badge" class="badge">Policy Active</span>
      <button id="emergency-btn" class="danger" onclick="toggleEmergency()">Emergency Stop</button>
    </div>
  </header>

  <main>
    <section class="card">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px;">
        <div>
          <h1 id="greeting">Welcome to COSSITO AI</h1>
          <div class="muted" id="subtitle">Connecting to local service...</div>
        </div>
        <div class="controls">
          <span id="mic-badge" class="badge">Mic OFF</span>
          <select id="mode-select" onchange="saveConfig()"></select>
        </div>
      </div>

      <div class="chat-box" id="chat-box"></div>

      <form class="composer" onsubmit="sendMessage(event)">
        <button type="button" id="mic-btn" onclick="toggleMic()" title="Click to speak in English">Mic</button>
        <input id="msg-input" type="text" placeholder="Type or click Mic to speak in English..." autocomplete="off" />
        <button type="button" id="stop-speak-btn" class="danger" onclick="stopSpeaking()" style="display:none;">Stop Voice</button>
        <button class="primary" type="submit" id="send-btn">Send</button>
      </form>
      <div class="muted" id="voice-status"></div>
    </section>

    <aside style="display:flex; flex-direction:column; gap:18px;">
      <section class="card">
        <h2>Voice Assistant (English)</h2>
        <div class="controls">
          <select id="voice-select" onchange="saveVoiceConfig()" style="flex:1;"></select>
        </div>
        <div class="metric-row">
          <span>Speaking Speed</span>
          <span id="speed-val">1.0x</span>
        </div>
        <input id="speed-slider" type="range" min="0.7" max="1.5" step="0.05" value="1.0" oninput="onSpeedInput(this.value)" onchange="saveVoiceConfig()" style="width:100%;" />
        <div class="controls" style="justify-content:space-between;">
          <label style="display:flex; align-items:center; gap:6px; font-size:13px; cursor:pointer;">
            <input type="checkbox" id="auto-tts-chk" onchange="saveVoiceConfig()" checked />
            Auto-speak replies
          </label>
          <button type="button" onclick="speakText('Hello! I am Cossito AI. Your English voice assistant is ready.')">Test Voice</button>
        </div>
      </section>

      <section class="card">
        <h2>AI Provider & Secure API Key</h2>
        <div class="controls">
          <select id="provider-select" onchange="onProviderChanged()" style="flex:1;">
            <option value="openai">OpenAI</option>
            <option value="gemini">Google Gemini</option>
          </select>
          <select id="model-select" onchange="saveModel()" style="flex:1;"></select>
        </div>
        <div class="muted" id="key-status-text">Checking key status...</div>
        <div class="controls">
          <input id="api-key-input" type="password" placeholder="Paste API key (stored in Credential Manager)" style="flex:1;" autocomplete="off" />
          <button class="primary" onclick="saveApiKey()">Save Key</button>
        </div>
        <div class="controls">
          <button onclick="testConnection()">Test Connection</button>
          <span class="muted" id="key-feedback"></span>
        </div>
      </section>

      <section class="card">
        <h2>Windows System Health</h2>
        <div class="metric-row"><span>CPU</span><span id="cpu-val">-</span></div>
        <div class="bar"><div id="cpu-bar" style="width:0%"></div></div>
        <div class="metric-row"><span>Memory (RAM)</span><span id="ram-val">-</span></div>
        <div class="bar"><div id="ram-bar" style="width:0%"></div></div>
        <div class="metric-row"><span>Storage</span><span id="disk-val">-</span></div>
        <div class="bar"><div id="disk-bar" style="width:0%"></div></div>
        <div class="muted" id="sys-meta">-</div>
      </section>

      <section class="card">
        <h2>Recent Audited Activity</h2>
        <div id="activity-list" style="display:flex; flex-direction:column; gap:6px; max-height:240px; overflow-y:auto;"></div>
      </section>
    </aside>
  </main>

  <script>
    let currentConvId = null;
    let lastStatus = null;
    let recognition = null;
    let isListening = false;
    let currentAudio = null;

    function addBubble(role, text, isErr = false) {
      const box = document.getElementById("chat-box");
      const div = document.createElement("div");
      div.className = "bubble " + (isErr ? "err" : role);
      const body = document.createElement("div");
      body.textContent = text;
      div.appendChild(body);
      if (role === "assistant" && !isErr && text) {
        const actions = document.createElement("div");
        actions.style.marginTop = "6px";
        const spkBtn = document.createElement("button");
        spkBtn.type = "button";
        spkBtn.textContent = "Speak";
        spkBtn.style.padding = "3px 10px";
        spkBtn.style.fontSize = "11px";
        spkBtn.onclick = () => speakText(text);
        actions.appendChild(spkBtn);
        div.appendChild(actions);
      }
      box.appendChild(div);
      box.scrollTop = box.scrollHeight;
    }

    function setMicUI(active, msg = "") {
      isListening = active;
      const badge = document.getElementById("mic-badge");
      const btn = document.getElementById("mic-btn");
      const st = document.getElementById("voice-status");
      if (active) {
        badge.textContent = "MIC ACTIVE — Listening";
        badge.className = "badge ok";
        btn.textContent = "Stop Mic";
        btn.className = "danger";
      } else {
        badge.textContent = "Mic OFF";
        badge.className = "badge";
        btn.textContent = "Mic";
        btn.className = "";
      }
      if (msg !== "") st.textContent = msg;
    }

    function toggleMic() {
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) {
        document.getElementById("voice-status").textContent =
          "Browser speech recognition is unavailable here. Try Chrome/Edge or use the desktop Voice Assistant.";
        return;
      }
      if (isListening && recognition) {
        recognition.stop();
        return;
      }
      stopSpeaking();
      recognition = new SR();
      recognition.lang = "en-US";
      recognition.interimResults = true;
      recognition.continuous = false;

      let finalTranscript = "";
      recognition.onstart = () => setMicUI(true, "Listening in English...");
      recognition.onresult = (event) => {
        let interim = "";
        for (let i = event.resultIndex; i < event.results.length; i++) {
          const t = event.results[i][0].transcript;
          if (event.results[i].isFinal) finalTranscript += t + " ";
          else interim += t;
        }
        document.getElementById("msg-input").value = (finalTranscript + interim).trim();
      };
      recognition.onerror = (ev) => {
        setMicUI(false, "Microphone error: " + ev.error);
      };
      recognition.onend = () => {
        const text = document.getElementById("msg-input").value.trim();
        setMicUI(false, text ? "Heard: " + text : "");
        if (text) {
          sendMessage({ preventDefault: () => {} });
        }
      };
      recognition.start();
    }

    function stopSpeaking() {
      if (currentAudio) {
        currentAudio.pause();
        currentAudio.src = "";
        currentAudio = null;
      }
      if ("speechSynthesis" in window) {
        window.speechSynthesis.cancel();
      }
      document.getElementById("stop-speak-btn").style.display = "none";
      document.getElementById("voice-status").textContent = "";
    }

    async function speakText(text) {
      if (!text) return;
      stopSpeaking();
      const voice = document.getElementById("voice-select").value || "en-US-AriaNeural";
      const speed = parseFloat(document.getElementById("speed-slider").value || "1.0");
      const stopBtn = document.getElementById("stop-speak-btn");
      const st = document.getElementById("voice-status");
      stopBtn.style.display = "inline-block";
      st.textContent = "Speaking...";

      try {
        const res = await fetch("/api/tts", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ text, voice, speed })
        });
        if (!res.ok) throw new Error("TTS HTTP " + res.status);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const audio = new Audio(url);
        currentAudio = audio;
        audio.onended = () => {
          URL.revokeObjectURL(url);
          if (currentAudio === audio) currentAudio = null;
          stopBtn.style.display = "none";
          st.textContent = "";
        };
        audio.onerror = () => {
          URL.revokeObjectURL(url);
          stopBtn.style.display = "none";
          st.textContent = "Audio playback failed.";
        };
        await audio.play();
      } catch (_err) {
        // Fallback to browser built-in English SpeechSynthesis
        if ("speechSynthesis" in window) {
          const u = new SpeechSynthesisUtterance(text);
          u.lang = "en-US";
          u.rate = speed;
          u.onend = () => { stopBtn.style.display = "none"; st.textContent = ""; };
          u.onerror = () => { stopBtn.style.display = "none"; st.textContent = ""; };
          window.speechSynthesis.speak(u);
        } else {
          stopBtn.style.display = "none";
          st.textContent = "Voice synthesis unavailable.";
        }
      }
    }

    function onSpeedInput(val) {
      document.getElementById("speed-val").textContent = parseFloat(val).toFixed(2) + "x";
    }

    async function saveVoiceConfig() {
      const voice_name_en = document.getElementById("voice-select").value;
      const voice_speed = parseFloat(document.getElementById("speed-slider").value || "1.0");
      const auto_tts_reply = document.getElementById("auto-tts-chk").checked;
      await fetch("/api/config", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ voice_name_en, voice_speed, auto_tts_reply })
      });
    }

    function populateModels(data) {
      const prov = data.provider;
      const modelSel = document.getElementById("model-select");
      const list = prov === "gemini" ? data.gemini_models : data.openai_models;
      const current = prov === "gemini" ? data.gemini_model : data.openai_model;
      modelSel.innerHTML = "";
      for (const m of list) {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = m;
        modelSel.appendChild(opt);
      }
      modelSel.value = current;
    }

    async function refreshStatus() {
      const res = await fetch("/api/status");
      const data = await res.json();
      lastStatus = data;
      document.getElementById("greeting").textContent = data.greeting;
      document.getElementById("subtitle").textContent = data.subtitle;

      const provLabel = data.provider === "gemini" ? "Gemini" : "OpenAI";
      const apiBadge = document.getElementById("api-badge");
      if (data.api_key.configured) {
        apiBadge.textContent = provLabel + " Ready · " + data.model;
        apiBadge.className = "badge ok";
      } else {
        apiBadge.textContent = provLabel + " Key Required";
        apiBadge.className = "badge warn";
      }

      document.getElementById("provider-select").value = data.provider;
      populateModels(data);
      document.getElementById("key-status-text").textContent =
        "Active (" + provLabel + "): " + data.api_key.masked_preview + " · " + data.api_key.source;

      const lockBadge = document.getElementById("lock-badge");
      const emBtn = document.getElementById("emergency-btn");
      if (data.emergency_locked) {
        lockBadge.textContent = "LOCKED (Emergency Stop)";
        lockBadge.className = "badge warn";
        emBtn.textContent = "Resume Execution";
      } else {
        lockBadge.textContent = "Policy Active";
        lockBadge.className = "badge ok";
        emBtn.textContent = "Emergency Stop";
      }

      const modeSel = document.getElementById("mode-select");
      if (modeSel.options.length === 0) {
        for (const m of data.modes) {
          const opt = document.createElement("option");
          opt.value = m.key;
          opt.textContent = m.label + " Mode";
          modeSel.appendChild(opt);
        }
      }
      modeSel.value = data.personality_mode;

      const voiceSel = document.getElementById("voice-select");
      if (voiceSel.options.length === 0 && data.english_voices) {
        for (const v of data.english_voices) {
          const opt = document.createElement("option");
          opt.value = v.id;
          opt.textContent = v.label;
          voiceSel.appendChild(opt);
        }
      }
      if (data.voice_name_en) voiceSel.value = data.voice_name_en;
      if (data.voice_speed) {
        document.getElementById("speed-slider").value = data.voice_speed;
        document.getElementById("speed-val").textContent = parseFloat(data.voice_speed).toFixed(2) + "x";
      }
      document.getElementById("auto-tts-chk").checked = !!data.auto_tts_reply;

      const s = data.system;
      document.getElementById("cpu-val").textContent = s.cpu_percent + "%";
      document.getElementById("cpu-bar").style.width = Math.min(100, s.cpu_percent) + "%";
      document.getElementById("ram-val").textContent = s.ram_used_gb + " / " + s.ram_total_gb + " GB (" + s.ram_percent + "%)";
      document.getElementById("ram-bar").style.width = Math.min(100, s.ram_percent) + "%";
      document.getElementById("disk-val").textContent = s.disk_used_gb + " / " + s.disk_total_gb + " GB (" + s.disk_percent + "%)";
      document.getElementById("disk-bar").style.width = Math.min(100, s.disk_percent) + "%";
      document.getElementById("sys-meta").textContent = s.os_summary + " · Health: " + s.health_label + " · Uptime: " + s.uptime_hours + "h";
    }

    async function refreshActivity() {
      const res = await fetch("/api/activity");
      const data = await res.json();
      const list = document.getElementById("activity-list");
      list.innerHTML = "";
      for (const item of data.activity.slice(0, 8)) {
        const div = document.createElement("div");
        div.className = "list-item";
        div.textContent = "[" + item.category + "] " + item.action + (item.details ? " — " + item.details : "") + " (" + item.status + ")";
        list.appendChild(div);
      }
    }

    async function saveConfig() {
      await fetch("/api/config", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({
          personality_mode: document.getElementById("mode-select").value,
          language: "en"
        })
      });
      refreshStatus();
    }

    async function onProviderChanged() {
      const prov = document.getElementById("provider-select").value;
      await fetch("/api/config", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ ai_provider: prov })
      });
      document.getElementById("key-feedback").textContent = "";
      refreshStatus();
    }

    async function saveModel() {
      const prov = document.getElementById("provider-select").value;
      const model = document.getElementById("model-select").value;
      const payload = prov === "gemini" ? { gemini_model: model } : { ai_model: model };
      await fetch("/api/config", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify(payload)
      });
      refreshStatus();
    }

    async function saveApiKey() {
      const inp = document.getElementById("api-key-input");
      const fb = document.getElementById("key-feedback");
      const prov = document.getElementById("provider-select").value;
      const key = inp.value.trim();
      if (!key) { fb.textContent = "Enter an API key first."; return; }
      const res = await fetch("/api/keys", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ provider: prov, api_key: key })
      });
      const data = await res.json();
      inp.value = "";
      fb.textContent = data.message || (data.ok ? "Saved." : "Failed.");
      refreshStatus();
      refreshActivity();
    }

    async function testConnection() {
      const fb = document.getElementById("key-feedback");
      fb.textContent = "Testing...";
      const res = await fetch("/api/test-connection", { method: "POST" });
      const data = await res.json();
      fb.textContent = data.message || (data.ok ? "Connected." : "Failed.");
      refreshActivity();
    }

    async function toggleEmergency() {
      await fetch("/api/emergency-stop", { method: "POST" });
      refreshStatus();
      refreshActivity();
    }

    async function sendMessage(e) {
      e.preventDefault();
      const inp = document.getElementById("msg-input");
      const btn = document.getElementById("send-btn");
      const msg = inp.value.trim();
      if (!msg) return;
      inp.value = "";
      addBubble("user", msg);
      btn.disabled = true;
      try {
        const res = await fetch("/api/chat", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({ message: msg, conversation_id: currentConvId })
        });
        const data = await res.json();
        if (data.conversation_id) currentConvId = data.conversation_id;
        if (data.ok) {
          addBubble("assistant", data.text);
          if (document.getElementById("auto-tts-chk").checked) {
            speakText(data.text);
          }
        } else {
          addBubble("assistant", data.error_message || data.text || "Request failed.", true);
        }
      } catch (err) {
        addBubble("assistant", "Network error: " + err, true);
      } finally {
        btn.disabled = false;
        refreshActivity();
      }
    }

    refreshStatus();
    refreshActivity();
    setInterval(refreshStatus, 4000);
  </script>
</body>
</html>
"""
