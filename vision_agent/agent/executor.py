# -*- coding: utf-8 -*-
"""Executor module - human-like browser action execution via Playwright."""

import asyncio
import logging
import os
import random

from playwright.sync_api import sync_playwright, Browser, BrowserContext, Page

from config import BROWSER, SCREENSHOT_DIR

logger = logging.getLogger("vision_agent")

# Status color mapping
STATUS_COLORS = {
    "thinking": "#eab308",
    "working": "#22c55e",
    "blocked": "#ef4444",
    "done": "#3b82f6",
}

# Overlay JS loaded from file
_OVERLAY_JS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "ui", "overlay.html"
)
with open(_OVERLAY_JS_PATH, "r", encoding="utf-8") as _f:
    OVERLAY_JS_CONTENT = _f.read()


def _page_border_js(color: str) -> str:
    """Generate JS to set page body outline color."""
    return (
        "document.body.style.outline = '3px solid " + color + "';"
        "document.body.style.outlineOffset = '0';"
    )


def _inject_overlay_js() -> str:
    """Generate the initial overlay injection JS snippet."""
    return """() => {
        if (document.getElementById('vision-agent-overlay')) return;
        if (window.__vision_agent_overlay && window.__vision_agent_overlay._injectOverlayDOM) {
            window.__vision_agent_overlay._injectOverlayDOM();
        }
    }"""


def update_overlay(page: Page, status: str, step: str, last_action: str) -> None:
    """Update the vision agent overlay with current status.

    Args:
        page: Playwright Page object.
        status: One of 'thinking', 'working', 'blocked', 'done'.
        step: Current step description.
        last_action: Last action performed (monospace display).
    """
    page.evaluate(
        "({ status, step, last_action }) => "
        "window.__vision_agent_overlay && window.__vision_agent_overlay.updateOverlay(status, step, last_action)",
        {"status": status, "step": step, "last_action": last_action},
    )
    # Update page border
    color = STATUS_COLORS.get(status, STATUS_COLORS["thinking"])
    page.evaluate(_page_border_js(color))


class ExecutorError(Exception):
    """Raised when a browser action fails (timeout, element not found, etc.)."""


class BrowserAgent:
    """Playwright-based browser agent with human-like mouse movement."""

    def __init__(self):
        """Launch Playwright, open browser per config.BROWSER, persistent context."""
        self._pw = sync_playwright().start()
        launch_opts = {"headless": True, "slow_mo": 0}

        if BROWSER == "firefox":
            self._browser = self._pw.firefox.launch(**launch_opts)
        elif BROWSER == "webkit":
            self._browser = self._pw.webkit.launch(**launch_opts)
        else:
            self._browser = self._pw.chromium.launch(**launch_opts)

        self._context: BrowserContext = self._browser.new_context()
        self._page: Page = self._context.new_page()
        self._step_counter = 0

        # Setup page load handler for overlay re-injection
        def _on_load():
            self._page.evaluate(_inject_overlay_js())

        self._page.on("load", _on_load)

        # Initial injection
        self._page.evaluate(_inject_overlay_js())

    @property
    def page(self) -> Page:
        """Access the current Playwright Page object."""
        return self._page

    def _move_human(self, x: int, y: int):
        """Move mouse to (x, y) in 10 small steps with random ±3px jitter each step.

        Simulates a human-like arc rather than an instant jump.
        """
        for _ in range(10):
            target_x = x + random.randint(-3, 3)
            target_y = y + random.randint(-3, 3)
            self._page.mouse.move(target_x, target_y, steps=1)

    def navigate(self, url: str) -> str:
        """Navigate to URL with wait_until='domcontentloaded', timeout=15000.

        Returns:
            Page title after navigation.

        Raises:
            ExecutorError: On Playwright timeout.
        """
        update_overlay(self._page, "thinking", f"Navigating to {url}", "")
        try:
            self._page.goto(url, wait_until="domcontentloaded", timeout=15000)
        except Exception as e:
            logger.error("\u26a0\ufe0f Timeout: navigate after 15s")
            update_overlay(self._page, "blocked", "Navigate failed", str(e))
            raise ExecutorError(f"navigate timeout: {e}")

        title = self._page.title()
        update_overlay(self._page, "working", f"Navigated to {title}", "")
        return title

    def click(self, element_id: int, element_map: dict) -> None:
        """Click an element identified by its SoM element_map ID.

        Moves the mouse to the element center using a human-like arc (10 steps,
        ±3px jitter), then clicks.

        Args:
            element_id: The numeric ID from element_map.
            element_map: Mapping from SOM {id: {tag, role, bbox, text_content}}.

        Raises:
            ExecutorError: If element_id not in element_map.
        """
        if element_id not in element_map:
            logger.error(f"\u26a0 Element ID {element_id} not in SoM map")
            raise ExecutorError(f"Element ID {element_id} not in SoM map")

        bbox = element_map[element_id]["bbox"]  # (x, y, width, height)
        cx = int(bbox[0] + bbox[2] / 2)
        cy = int(bbox[1] + bbox[3] / 2)

        logger.info(f"\u25b6 click element {element_id} @ ({cx}, {cy})")
        update_overlay(self._page, "working", f"Step {element_id}", f"click @{cx},{cy}")

        self._move_human(cx, cy)
        self._page.mouse.click(cx, cy)

    def type_text(self, element_id: int, element_map: dict, text: str) -> None:
        """Type text into an element identified by SoM element_map ID.

        First clicks the element to focus, then types with random 40-90ms delay per char.

        Args:
            element_id: The numeric ID from element_map.
            element_map: Mapping from SOM.
            text: Text to type.

        Raises:
            ExecutorError: If element_id not in element_map.
        """
        if element_id not in element_map:
            logger.error(f"\u26a0 Element ID {element_id} not in SoM map")
            raise ExecutorError(f"Element ID {element_id} not in SoM map")

        # Click element first to focus
        self.click(element_id, element_map)

        logger.info(f"\u25b6 type '{text}' into element {element_id}")
        update_overlay(
            self._page, "working", f"Step {element_id}", f"type '{text}'"
        )

        # Type with human-like random delay per character
        for char in text:
            delay_ms = random.uniform(40, 90)
            self._page.keyboard.type(char, delay=delay_ms)

    def scroll(self, direction: str, px: int) -> None:
        """Scroll the page.

        Args:
            direction: 'up' or 'down'.
            px: Pixels to scroll.

        Raises:
            ExecutorError: On timeout.
        """
        logger.info(f"\u25b6 scroll {direction} {px}px")
        update_overlay(
            self._page, "working", "Scrolling", f"{direction} {px}px"
        )

        try:
            scroll_amount = px if direction == "down" else -px
            self._page.mouse.wheel(0, scroll_amount)
        except Exception as e:
            logger.error("\u26a0\ufe0f Timeout: scroll after 15s")
            raise ExecutorError(f"scroll error: {e}")

    def wait(self, ms: int) -> None:
        """Wait asynchronously.

        Args:
            ms: Milliseconds to wait.
        """
        logger.info(f"\u25b6 wait {ms}ms")
        update_overlay(
            self._page, "thinking", "Waiting", f"{ms}ms"
        )
        asyncio.sleep(ms / 1000.0)

    def close(self) -> None:
        """Close browser and stop Playwright."""
        update_overlay(self._page, "done", "Session complete", "")
        self._page.close()
        self._context.close()
        self._browser.close()
        self._pw.stop()