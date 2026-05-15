# -*- coding: utf-8 -*-
"""Vision Browser Agent — Main entry point with interactive input loop."""

import json
import logging
import os
import sys
import time
import traceback
from datetime import datetime

import requests

from vision_agent.env_loader import load_env
from vision_agent.agent import BrowserAgent, ExecutorError, decompose_intent
from vision_agent.agent.som import generate_som_screenshot
from vision_agent.agent.perception import decide_action
from vision_agent.agent.executor import update_overlay
from vision_agent.logger import setup_logger
from config import (
    OLLAMA_BASE_URL,
    PLANNER_MODEL,
    VISION_MODEL,
    SCREENSHOT_DIR,
)

# Load .env before anything else
load_env()

logger = setup_logger("vision_agent")

BANNER = """
╔══════════════════════════════════════════╗
║       Vision Agent — Browser Control     ║
║   Type a command, Enter to run           ║
║   Ctrl+C to quit                         ║
╚══════════════════════════════════════════╝
"""

MAX_ITERATIONS_PER_STEP = 20

# Session tracking
_session = {
    "command": "",
    "steps_total": 0,
    "steps_done": 0,
    "steps_skipped": 0,
    "actions_taken": [],
    "duration_seconds": 0.0,
    "errors": [],
}


def _check_ollama() -> bool:
    """Ping Ollama REST API. Exit if not running."""
    try:
        resp = requests.get(f"{OLLAMA_BASE_URL}/api/tags", timeout=10)
        resp.raise_for_status()
        data = resp.json()
        models = [m.get("name", "") for m in data.get("models", [])]

        # Check planner model
        if not any(PLANNER_MODEL in m for m in models):
            print(f"\n\u274c Model {PLANNER_MODEL} not found.")
            print(f"   Run: ollama pull {PLANNER_MODEL}")
            return False

        # Check vision model
        if not any(VISION_MODEL in m for m in models):
            print(f"\n\u274c Model {VISION_MODEL} not found.")
            print(f"   Run: ollama pull {VISION_MODEL}")
            return False

        return True
    except requests.exceptions.ConnectionError:
        print("\u274c Ollama not running.")
        print("   Start with: ollama serve")
        return False
    except Exception as e:
        print(f"\u274c Ollama check failed: {e}")
        return False


def _check_playwright() -> bool:
    """Verify Playwright browsers are installed."""
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
        return True
    except ImportError:
        print("\u274c Playwright not installed.")
        print("   Run: python -m playwright install chromium")
        return False


def _save_screenshot(page, action_info: str) -> str:
    """Save screenshot to logs/screenshots/<timestamp>.png."""
    os.makedirs(SCREENSHOT_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"screenshot_{timestamp}_{action_info}.png"
    path = os.path.join(SCREENSHOT_DIR, filename)
    try:
        page.screenshot(path=path, full_page=False)
        return path
    except Exception:
        return ""


def _write_session_summary(start_time: float, command: str, errors: list) -> None:
    """Write session summary JSON to logs/session_<timestamp>.json."""
    _session["command"] = command
    _session["duration_seconds"] = round(time.time() - start_time, 2)
    _session["errors"] = errors

    os.makedirs("logs", exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = f"logs/session_{timestamp}.json"

    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(_session, f, indent=2, default=str)
        logger.info(f"Session summary saved to {path}")
    except OSError as e:
        logger.error(f"Failed to save session summary: {e}")


def _log_action_to_file(action: dict) -> None:
    """Append action dict to logs/agent_actions.log."""
    os.makedirs("logs", exist_ok=True)
    try:
        with open("logs/agent_actions.log", "a", encoding="utf-8") as f:
            f.write(json.dumps(action, default=str) + "\n")
    except OSError:
        pass


def _execute_action(agent: BrowserAgent, action: dict) -> None:
    """Execute an action dict via BrowserAgent methods."""
    act = action.get("action", "")

    if act == "click":
        element_id = action.get("element_id")
        if element_id is None:
            raise ExecutorError("click action missing element_id")
        agent.click(element_id, agent._last_element_map)

    elif act == "type":
        element_id = action.get("element_id")
        text = action.get("text", "")
        if element_id is None:
            raise ExecutorError("type action missing element_id")
        agent.type_text(element_id, agent._last_element_map, text)

    elif act == "scroll":
        direction = action.get("direction", "down")
        px = action.get("px", 300)
        agent.scroll(direction, px)

    elif act == "navigate":
        url = action.get("url", "")
        agent.navigate(url)

    elif act == "wait":
        ms = action.get("ms", 1000)
        agent.wait(ms)

    elif act == "done":
        pass

    elif act == "blocked":
        reason = action.get("reason", "unknown")
        raise ExecutorError(f"blocked: {reason}")


def _handle_captcha(agent: BrowserAgent, step_goal: str) -> str:
    """Handle CAPTCHA detected by VLM. Returns 'retry', 'skip', or 'quit'."""
    update_overlay(agent.page, "blocked", step_goal, "CAPTCHA — solve manually")
    print("\n\u26a0\ufe0f  CAPTCHA detected — please solve manually in the browser.")
    reply = input("[Enter] done | 'q' quit >> ").strip().lower()
    if reply == "q":
        return "quit"
    return "retry"


def main():
    """Main interactive input loop."""
    # Startup checks
    if not _check_ollama():
        sys.exit(1)
    if not _check_playwright():
        sys.exit(1)

    print(BANNER)

    while True:
        command = input(">> ").strip()

        if not command:
            continue

        agent = None
        start_time = time.time()
        errors = []
        steps_skipped = 0

        try:
            # Launch browser agent
            logger.info(f"Starting agent for command: {command}")
            agent = BrowserAgent()
            agent._last_element_map = {}

            # Decompose intent
            steps = decompose_intent(command)
            _session["steps_total"] = len(steps)

            # Execute each step
            for step_idx, step in enumerate(steps, 1):
                step_goal = step.get("goal", f"Step {step_idx}")
                update_overlay(agent.page, "thinking", step_goal, "\u2014")

                history = []
                step_done = False

                for iteration in range(MAX_ITERATIONS_PER_STEP):
                    try:
                        # Generate SOM
                        screenshot_bytes, element_map = generate_som_screenshot(
                            agent.page
                        )
                        agent._last_element_map = element_map

                        # Save screenshot for post-debug
                        snap_path = _save_screenshot(
                            agent.page, f"step{step_idx}_iter{iteration}"
                        )
                        if snap_path:
                            logger.debug(f"Screenshot saved: {snap_path}")

                    except ExecutorError as e:
                        logger.error(f"SoM generation failed: {e}")
                        errors.append(f"Step {step_idx} SoM failed: {e}")
                        break

                    # Decide action
                    action = decide_action(
                        screenshot_bytes, element_map, step_goal, history
                    )

                    act_type = action.get("action", "?")

                    # Log action
                    _log_action_to_file(action)
                    logger.info(f"Action: {act_type}")

                    # Handle done
                    if act_type == "done":
                        update_overlay(
                            agent.page, "working", step_goal, "\u2713 done"
                        )
                        step_done = True
                        break

                    # Handle blocked
                    if act_type == "blocked":
                        reason = action.get("reason", "unknown")
                        logger.warning(f"\u26a0\ufe0f Agent blocked: {reason}")
                        update_overlay(
                            agent.page, "blocked", step_goal, f"blocked: {reason}"
                        )

                        # CAPTCHA handling
                        if "captcha" in reason.lower():
                            handler = _handle_captcha(agent, step_goal)
                            if handler == "quit":
                                agent.close()
                                _write_session_summary(
                                    start_time, command, errors
                                )
                                sys.exit(0)
                            elif handler == "skip":
                                steps_skipped += 1
                                break
                            continue

                        # Other blocked: ask user
                        reply = input(
                            f"\nAgent blocked: {reason}. "
                            "[Enter] retry | 's' skip step | 'q' quit >> "
                        ).strip().lower()

                        if reply == "q":
                            agent.close()
                            _write_session_summary(start_time, command, errors)
                            return
                        elif reply == "s":
                            steps_skipped += 1
                            break
                        else:
                            history.append(f"blocked: {reason}")
                            continue

                    # Execute action
                    try:
                        _execute_action(agent, action)
                        _session["actions_taken"].append(
                            {"step": step_idx, "action": action}
                        )
                    except ExecutorError as e:
                        logger.error(f"Execution error: {e}")
                        errors.append(f"Step {step_idx} exec: {e}")
                        update_overlay(
                            agent.page, "blocked", step_goal, str(e)
                        )
                        break

                    # Update overlay
                    history.append(f"{act_type}: {action}")
                    update_overlay(
                        agent.page, "working", step_goal, f"{act_type}"
                    )

                # Max iterations check
                if not step_done and iteration >= MAX_ITERATIONS_PER_STEP - 1:
                    logger.error(f"Max iterations reached for step {step_idx}")
                    errors.append(f"Step {step_idx}: max iterations")
                    update_overlay(
                        agent.page, "blocked", step_goal, "max iterations"
                    )

            # Mark steps done
            _session["steps_done"] = len(steps) - steps_skipped
            _session["steps_skipped"] = steps_skipped

            # Done overlay
            update_overlay(agent.page, "done", "All steps complete", "\u2014")
            logger.info("\u2705 Task complete")

            # Ask to run another command
            while True:
                again = input("\nRun another command? (y/n) ").strip().lower()
                if again == "y":
                    agent.close()
                    break
                elif again == "n":
                    agent.close()
                    print("Goodbye.")
                    _write_session_summary(start_time, command, errors)
                    return
                else:
                    print("Please enter 'y' or 'n'.")

        except KeyboardInterrupt:
            print("\nInterrupted. Closing...")
            if agent:
                agent.close()
            _write_session_summary(start_time, command, errors)
            sys.exit(0)

        except Exception as e:
            tb = traceback.format_exc()
            logger.error(f"Unhandled error:\n{tb}")
            errors.append(str(e))
            print(f"\nError: {e}")
            input("Press Enter to continue...")
            if agent:
                try:
                    agent.close()
                except Exception:
                    pass


if __name__ == "__main__":
    main()