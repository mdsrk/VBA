"""Planner module - decomposes user intent into ordered browser automation steps."""

import json
import logging
import requests
from typing import Optional

from config import OLLAMA_BASE_URL, PLANNER_MODEL

logger = logging.getLogger("vision_agent")

SYSTEM_PROMPT = (
    "You are a browser task planner. Convert user intent into ordered steps.\n"
    "Each step: {step_id, goal, expected_url_contains (optional), done_signal}.\n"
    "done_signal = what you expect to see on screen when step is complete.\n"
    "Return ONLY valid JSON array. No markdown. No explanation."
)


class PlannerError(Exception):
    """Raised when planning fails (API error or JSON parse failure)."""


def decompose_intent(user_command: str, model: Optional[str] = None) -> list[dict]:
    """Decompose a user command into an ordered list of browser automation steps.

    Calls the Ollama REST API at config.OLLAMA_BASE_URL with model config.PLANNER_MODEL.

    Args:
        user_command: The user's high-level intent (e.g. "Search for basmati rice on blinkit.com").
        model: Optional override for the Ollama model name. Defaults to config.PLANNER_MODEL.

    Returns:
        List of step dicts, each with:
            - step_id (int)
            - goal (str)
            - expected_url_contains (str, optional)
            - done_signal (str)

    Raises:
        PlannerError: If the API call fails or the response cannot be parsed as JSON.
    """
    llm_model = model or PLANNER_MODEL
    url = f"{OLLAMA_BASE_URL}/api/generate"

    payload = {
        "model": llm_model,
        "prompt": user_command,
        "system": SYSTEM_PROMPT,
        "stream": False,
    }

    response = requests.post(url, json=payload, timeout=120)
    response.raise_for_status()

    raw_response = response.json().get("response", "").strip()

    # Strict JSON parse
    try:
        steps = json.loads(raw_response)
    except json.JSONDecodeError as e:
        logger.error(f"JSON parse failed. Raw response: {raw_response}")
        raise PlannerError(f"Failed to parse planner response as JSON: {e}")

    if not isinstance(steps, list):
        logger.error(f"Expected array, got: {type(steps).__name__}. Raw: {raw_response}")
        raise PlannerError("Planner response is not a JSON array.")

    # Log full plan to file at DEBUG
    logger.debug(f"Full plan: {json.dumps(steps, indent=2)}")

    # Log each step to console at INFO
    for step in steps:
        step_id = step.get("step_id", "?")
        goal = step.get("goal", "")
        logger.info(f"\U0001f4cb Step {step_id}: {goal}")

    return steps