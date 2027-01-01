# Jarvis — Voice Assistant

A cross-platform **Jarvis** voice assistant with hands-free `"Jarvis"` wake-word activation, real tool-calling actions, multi-provider AI + neural voice support, and a calm, animated **Sky-inspired Web Orb** interface.

Works **immediately out of the box with zero API keys** (free Edge Neural TTS + built-in offline action router), and seamlessly upgrades to **OpenAI**, **Google Gemini**, or local **Ollama** when configured.

## Highlights

- **Sky-inspired Animated Voice Orb**: Real-time fluid Canvas 2D orb that reacts smoothly to your microphone input and Jarvis's spoken audio amplitude across `idle`, `listening`, `thinking`, `speaking`, `confirm`, and `error` states (light & dark themes).
- **Hands-free Wake Word (`"Jarvis"`)**:
  - Built-in continuous browser wake-word detection (Chrome / Edge) with zero extra C-library setup, chime feedback, continuous conversation follow-up, and barge-in interruption (tap orb or press `Space`).
  - Optional local desktop microphone wake-word listener (`openWakeWord` `hey_jarvis` or Picovoice Porcupine) via `requirements-voice.txt`.
- **Natural Conversational Voice**:
  - **Edge Neural TTS** (free, no API key): `AvaNeural` (warm Sky-like US female), `EmmaNeural`, `AndrewNeural`, `SoniaNeural`, `NeerjaNeural`, `PrabhatNeural`.
  - **OpenAI TTS** (`nova`, `coral`, `shimmer`, `sage`, `alloy`, `echo`) when `OPENAI_API_KEY` is set.
  - Browser `speechSynthesis` fallback.
- **Multi-Provider AI Brain**:
  - `auto` (default): automatically selects **OpenAI → Gemini → local Ollama → built-in Offline Action Router**.
  - Native function/tool calling across all LLM providers.
- **Cross-Platform Action Tools** (Windows, macOS, Linux):
  - **System**: open apps, open websites/shortcuts, volume (`0–100`, `up`/`down`/`mute`/`unmute`), screenshots, CPU/RAM/disk/battery stats, lock/sleep (with confirmation gate).
  - **Web & Info**: DuckDuckGo web search, live weather (`wttr.in`), latest news headlines (RSS), Wikipedia quick answers, YouTube search/play.
  - **Productivity**: live countdown timers with WebSocket alerts, persistent SQLite reminders & notes, clipboard read/write, bounded file search, safe AST math evaluator, current date/time.
  - **Dev & Terminal**: open VS Code, `git status`, list local git projects, safe allowlisted read-only terminal commands (blocks chaining, pipes, and destructive commands).

## Quick Start

### 1. Clone & install

```bash
git clone https://github.com/Balaji-B29/jarvis.git
cd jarvis

python3 -m venv .venv
# Windows:
.venv\Scripts\activate
# macOS / Linux:
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Optional: configure AI & voice provider

```bash
cp .env.example .env
```

Edit `.env` to add an `OPENAI_API_KEY`, `GEMINI_API_KEY`, or leave it blank to use free local **Ollama** or the built-in **offline action router** with free **Edge Neural TTS**.

### 3. Run Jarvis

```bash
python run.py
```

Jarvis launches at `http://127.0.0.1:8765` and opens your browser automatically.

- Click the **Ear** button in the bottom dock to enable continuous **`"Jarvis"`** wake-word listening (works best in Chrome or Edge).
- Click the **Orb** / **Mic** button (or press **`Space`**) anytime to speak or interrupt Jarvis while speaking.
- Use the top-right icons to open **Activity & Transcript**, **Workspace** (timers, reminders, notes), **Theme** (light/dark), and **Settings**.

### Optional: Always-on local microphone wake word

If you want headless desktop microphone wake-word detection using `openWakeWord`:

```bash
pip install -r requirements-voice.txt
```

Then set `JARVIS_LOCAL_MIC=true` in `.env`.

## Example Voice Commands

- *"Hey Jarvis, what time is it?"*
- *"Jarvis, what's the weather in Bengaluru?"*
- *"Set a 5 minute timer for coffee"*
- *"Remind me to push my code in 20 minutes"*
- *"Take a note: build the voice demo tomorrow"*
- *"Open GitHub"* / *"Open VS Code"*
- *"Play lo-fi beats on YouTube"*
- *"Turn the volume down"* / *"Mute"*
- *"Check system stats"*
- *"Check git status"*
- *"Take a screenshot"*
- *"Lock my computer"* *(asks for Yes/No confirmation first)*
- *"What is 25 times 48?"*

## Architecture

```text
jarvis/
├── config.py              # Typed .env settings & runtime overrides
├── storage.py             # SQLite persistence (notes, reminders, history)
├── assistant.py           # Orchestrator (tool loop, confirmations, TTS)
├── server.py              # FastAPI + WebSocket server + static UI
├── providers/             # OpenAI, Gemini, Ollama, Offline Fallback, Factory
├── tools/                 # System, Web, Productivity, Dev tool modules + Registry
├── voice/                 # Edge/OpenAI TTS, STT helper, Wake word detector
└── web/                   # Sky-inspired HTML/CSS/JS Web Orb interface
```

## Safety

- Sensitive power actions (`lock`, `sleep`) require explicit confirmation (`Yes` / `No` by voice or button).
- Terminal execution (`run_safe_command`) uses an argument-list allowlist of read-only commands and rejects shell chaining (`;`, `&&`, `||`, `|`, `` ` ``, `$()`, redirection) and destructive binaries.
- Math evaluation uses a restricted Python AST parser (never `eval`).
- `.env` and `data/` are excluded from git.

## Running Tests

```bash
pytest -v
```