# Vision Browser Agent

An AI-powered browser automation agent that uses vision language models to perceive web pages and execute multi-step tasks autonomously.

## Overview

The Vision Agent combines LLM planning, computer vision, and Playwright browser automation to execute complex web tasks. It:

1. **Plans** — decomposes a natural language goal into ordered steps
2. **Perceives** — uses a vision model to understand screenshots and identify interactive elements
3. **Executes** — performs actions with human-like mouse movements and typing delays

## Setup

### 1. Install Python Dependencies

```bash
pip install -r requirements.txt
```

Requirements:
- `playwright` — browser automation
- `pillow` — image annotation for Shape Overlay Maps
- `requests` — HTTP calls to Ollama
- `colorama` — colored console output

Install Playwright browsers:

```bash
python -m playwright install chromium
```

### 2. Install Ollama

Download from [https://ollama.ai](https://ollama.ai) and run:

```bash
ollama serve
```

### 3. Pull Required Models

```bash
ollama pull qwen3:8b
ollama pull qwen3vl:7b
```

| Model | Use |
|---|---|
| `qwen3:8b` | Task planning — decomposes goals into step sequences |
| `qwen3vl:7b` | Vision understanding — analyzes screenshots to decide actions |

### 4. Optional — Environment Override

Create a `.env` file in the project root to override defaults:

```env
OLLAMA_BASE_URL=http://localhost:11434
PLANNER_MODEL=qwen3:8b
VISION_MODEL=qwen3vl:7b
BROWSER=chromium
```

If no `.env` exists, the agent uses defaults from `config.py`.

## How to Run

```bash
python main.py
```

You will see:

```
╔══════════════════════════════════════════╗
║       Vision Agent — Browser Control     ║
║   Type a command, Enter to run           ║
║   Ctrl+C to quit                         ║
╚══════════════════════════════════════════╝

>>
```

Type a command and press Enter:

```
>> Navigate to blinkit.com and search for basmati rice
```

The agent will:
- Plan the steps
- Launch a browser
- Execute each step (navigate, click, type, scroll)
- Show a live overlay on the page and console progress
- Ask whether to run another command

### Keyboard Shortcuts

| Key | Action |
|---|---|
| `Enter` | Execute the typed command |
| `Ctrl+C` | Quit cleanly |
| `s` | Skip current step (when agent is blocked) |
| `q` | Quit immediately (when agent is blocked) |

## Project Structure

```
vision browser agent/
├── main.py                    # Interactive CLI entry point
├── config.py                  # Configuration constants
├── requirements.txt           # Python dependencies
├── README.md                  # This file
├── .env                       # Optional environment overrides
└── vision_agent/
    ├── __init__.py
    ├── env_loader.py          # .env file parser (stdlib only)
    ├── logger.py              # Colored console + daily-rotating file logger
    ├── agent/
    │   ├── __init__.py
    │   ├── planner.py         # Intent decomposition via Ollama
    │   ├── perception.py      # Vision-based action decision via Ollama
    │   ├── executor.py        # BrowserAgent with human-like mouse
    │   └── som.py             # Screenshot Overlay Map generation
    ├── ui/
    │   └── overlay.html       # Injectable JS overlay snippet
    └── logs/
        └── .gitkeep           # Placeholder for git
```

## Log File Locations

| File | Purpose |
|---|---|
| `logs/agent.log` | All logs (DEBUG+), daily rotation, 7-day retention |
| `logs/screenshots/*.png` | Screenshot captures for post-debug review |
| `logs/agent_actions.log` | JSON array of every action taken |
| `logs/session_YYYYMMDD_HHMMSS.json` | Session summary with steps, actions, errors, duration |

### Log Format

Console (colored):
```
[2026-05-15 20:30:00][INFO][executor] ▶ click element 3 @ (245, 380)
[2026-05-15 20:30:01][INFO][perception] 🤖 VLM → action: click {element_id=3}
```

File (timestamped):
```
[2026-05-15 20:30:00][INFO][executor] ▶ click element 3 @ (245, 380)
```

## How It Works

### Planning Phase
1. User types a natural language goal
2. `planner.py` calls Ollama's `/api/generate` with the planner model
3. Response is parsed into ordered steps, each with `goal`, `done_signal`, and optional `expected_url_contains`

### Execution Loop (per step)
1. **Sense** — `som.py` captures a screenshot and draws numbered bounding boxes around interactive elements
2. **Think** — `perception.py` sends the annotated screenshot to the vision model
3. **Act** — `executor.py` executes the VLM's decision with human-like mouse movement (10-step arc with jitter) and random keystroke delay (40–90ms per character)

### Termination
- VLM returns `"action": "done"` → step complete
- Max iterations (20) reached → step skipped with ERROR log
- VLM returns `"action": "blocked"` → user prompted to retry, skip, or quit

## Troubleshooting

### Ollama Not Running

```
❌ Ollama not running.
   Start with: ollama serve
```

**Fix:** Start the Ollama service in a separate terminal:
```bash
ollama serve
```

### Model Missing

```
❌ Model qwen3vl:7b not found.
   Run: ollama pull qwen3vl:7b
```

**Fix:** Pull the missing model(s):
```bash
ollama pull qwen3:8b
ollama pull qwen3vl:7b
```

### Playwright Not Installed

```
❌ Playwright not installed.
   Run: python -m playwright install chromium
```

**Fix:** Install Playwright and its system dependencies:
```bash
pip install playwright
python -m playwright install chromium
```

### Import Error on Python 3.12+

If you see encoding errors when running, ensure your Python installation uses UTF-8:
```bash
set PYTHONUTF8=1
python main.py
```

### Browser Takes Too Long to Load

The agent waits up to 15 seconds per navigation. If pages are slow, increase the timeout in `executor.py`'s `navigate()` method.

## Architecture Diagram

```
User ──command──▶ main.py
                     │
                     ▼
              decompose_intent() ──▶ [step1, step2, ...]
                     │
                     ▼
              ┌── Inner Loop (max 20) ──┐
              │                         │
              ▼                         │
  generate_som_screenshot()             │
      │                                 │
      ▼                                 │
  page + red-boxed PNG + element_map     │
      │                                 │
      ▼                                 │
  decide_action() ──▶ Ollama /api/chat  │
      │                                 │
      ▼                                 │
  action dict (click/type/scroll/...)   │
      │                                 │
      ▼                                 │
  BrowserAgent.execute() ──▶ Playwright │
      │                                 │
      ▼                                 │
  New screenshot ◀──────────────────────┘
```

## License

Internal use.