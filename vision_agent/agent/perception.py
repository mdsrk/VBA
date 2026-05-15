"""Perception module - vision-based action decision via Ollama vision models."""

import base64
import io
import json
import logging

import requests

from config import OLLAMA_BASE_URL, VISION_MODEL

logger = logging.getLogger("vision_agent")

SYSTEM_PROMPT = (
    "You control a browser. You see numbered interactive elements in red boxes.\n"
    "Respond ONLY with JSON. No markdown.\n"
    "Actions available: click (element_id), type (element_id, text), scroll (direction: up|down, px: int),\n"
    "navigate (url), wait (ms: int), done, blocked (reason: str)"
)

ACTION_SCHEMA = (
    '{"action": "click", "element_id": 3}\n'
    '{"action": "type", "element_id": 5, "text": "basmati rice"}\n'
    '{"action": "scroll", "direction": "down", "px": 300}\n'
    '{"action": "navigate", "url": "https://..."}\n'
    '{"action": "wait", "ms": 1000}\n'
    '{"action": "done"}\n'
    '{"action": "blocked", "reason": "CAPTCHA detected"}'
)

RETRY_PROMPT_SUFFIX = (
    "\n\nIMPORTANT: Respond with ONLY a valid JSON object. "
    "No markdown formatting. No code blocks. No explanation. Just the JSON."
)


def _build_user_prompt(step_goal: str, history: list) -> str:
    recent_history = history[-5:] if history else []
    history_str = "; ".join(recent_history) if recent_history else "(none yet)"
    return (
        f"Goal: {step_goal}\n"
        f"Previous actions this step: {history_str}\n"
        f"What is the single next action?\n\n"
        f"Available actions schema:\n{ACTION_SCHEMA}"
    )


def _call_vlm(image_bytes: bytes, user_text: str, model: str, retry: bool = False) -> str:
    """Call Ollama /api/chat with image + text. Returns raw response string."""
    b64 = base64.b64encode(image_bytes).decode("utf-8")

    prompt = user_text
    if retry:
        prompt += RETRY_PROMPT_SUFFIX

    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": prompt,
                "images": [b64],
            },
        ],
        "stream": False,
    }

    url = f"{OLLAMA_BASE_URL}/api/chat"
    response = requests.post(url, json=payload, timeout=120)
    response.raise_for_status()

    return response.json()["message"]["content"]


def _parse_action(raw: str) -> dict:
    """Parse raw response string into a JSON action dict.

    Strips markdown code fences if present.
    Raises ValueError on parse failure.
    """
    cleaned = raw.strip()

    # Strip markdown code fences
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[1] if "\n" in cleaned else cleaned[3:]
        if cleaned.endswith("```"):
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

    return json.loads(cleaned)


def decide_action(
    screenshot_bytes: bytes,
    element_map: dict,
    step_goal: str,
    history: list,
    model: str = None,
) -> dict:
    """Decide the next browser action using a vision-language model.

    Calls Ollama vision endpoint POST /api/chat with config.VISION_MODEL.

    Args:
        screenshot_bytes: PNG bytes of annotated screenshot (from SOM).
        element_map: {element_id: {tag, role, bbox, text_content}} from SOM.
        step_goal: Current step goal string.
        history: List of previous action strings for context.
        model: Optional model name override. Defaults to config.VISION_MODEL.

    Returns:
        Action dict with keys: action, and optionally element_id, text, direction, px, url, ms, reason.

    Behavior:
        - First attempt: normal call.
        - If JSON parse fails: log WARN with raw response, retry once with explicit JSON reminder.
        - After 2 parse failures: return {"action": "blocked", "reason": "VLM parse error"}.
    """
    llm_model = model or VISION_MODEL
    user_text = _build_user_prompt(step_goal, history)

    # Log full prompt to file at DEBUG
    logger.debug(f"VLM prompt (user):\n{user_text}")

    attempts = 0
    max_attempts = 2

    while attempts < max_attempts:
        attempts += 1
        try:
            raw_response = _call_vlm(screenshot_bytes, user_text, llm_model, retry=(attempts > 1))

            # Log full response to file at DEBUG
            logger.debug(f"VLM response (raw):\n{raw_response}")

            action = _parse_action(raw_response)
            logger.info(
                f"\U0001f916 VLM \u2192 action: {action.get('action')} "
                f"{{{', '.join(f'{k}={v}' for k, v in action.items() if k != 'action')}}}"
            )
            return action

        except (json.JSONDecodeError, ValueError) as e:
            logger.warning(
                f"\u26a0\ufe0f VLM JSON parse failed (attempt {attempts}/{max_attempts}): "
                f"{e}. Raw: {raw_response!r}"
            )

            if attempts >= max_attempts:
                logger.warning("VLM: 2 parse failures — returning blocked")
                return {"action": "blocked", "reason": "VLM parse error"}

    # Should not reach here, but safeguard
    return {"action": "blocked", "reason": "VLM parse error"}