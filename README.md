# COSSITO AI

**COSSITO AI** is a modular Windows 11 personal AI assistant, autonomous task executor, and bilingual (English & Telugu) digital companion built with Python 3.12 and PySide6.

## Current Status: Phase 4 — Privacy & Security Engine

### Implemented in Phases 1–4
- **Modern PySide6 Desktop Interface**: Dark Navy & Charcoal Slate themes, animated assistant orb avatar, 13-module sidebar navigation, live system health dashboard (`psutil`), global **Emergency Stop**, and audited activity log viewer.
- **OpenAI Responses API Engine**: Streaming text conversations via `client.responses.create(...)`, cooperative **Stop Generation**, Copy Response, Speak playback, and structured diagnostics.
- **Natural Voice Assistant (English & తెలుగు)**: `faster-whisper` STT, `edge-tts` natural voices, visible mic indicator, ambient noise calibration, wake-word mode (`Hey Cossito` / `openWakeWord`), and instant **Interrupt / Stop**.
- **Command Understanding, Browser & Desktop Automation**: `CommandParser`, `TaskPlanner`, `ExecutionEngine`, Playwright browser/tab automation with login/CAPTCHA detection, allowlisted Windows app/window/file control, and step-by-step verification evidence.
- **Privacy & Security Engine**:
  - `SecretManager`: Windows Credential Manager + `.env` fallback (never persisted in plaintext).
  - `EncryptedLocalVault`: Fernet-encrypted local confidential storage backed by Credential Manager / Windows DPAPI.
  - `PrivacyManager`: Secret-pattern scanning (`sk-...`, bearer tokens, private keys, GitHub/AWS tokens) so secrets never enter SQLite chat history, plus secure overwrite+delete and Privacy Mode.
  - `PermissionManager` & `RiskChecker`: Live toggles for Browser/Desktop/File modules, blocked domains, allowed file roots, Level 1–3 risk tiers, and instant **Emergency Stop**.

### Upcoming Phases
- **Phase 5**: Personal Task Manager, recurring reminders, semantic memory, and Document Intelligence (PDF/DOCX/XLSX/PPTX/TXT/CSV).
- **Phase 4**: Risk-tiered permission manager (Levels 1–3) and interactive confirmation workflows.
- **Phase 5**: Personal Task Manager, reminders, and Document Intelligence (PDF/DOCX/XLSX/PPTX).
- **Phase 6**: Career Intelligence, Daily Technology News, and authorized Social Media assistance.
- **Phase 7**: Vision intelligence, Automation Studio workflows, and expanded testing.

---

## Setup on Windows 11

1. **Create and activate the virtual environment** (Python 3.12):
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

2. **Install Phase 1 dependencies**:
   ```powershell
   python -m pip install -r requirements.txt
   ```

3. **Configure your OpenAI API key** (choose one):
   - **Recommended**: Launch the app, open **Settings**, paste your OpenAI API key, and click **Save Key** (stores securely in Windows Credential Manager). Click **Test Connection** to verify.
   - **Alternative**: Copy `.env.example` to `.env` and set `OPENAI_API_KEY=...`.

4. **Run COSSITO AI**:
   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```

5. **Run the test suite**:
   ```powershell
   .\.venv\Scripts\python.exe -m pytest -v
   ```
