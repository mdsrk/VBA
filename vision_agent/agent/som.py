"""SOM (Screenshot Overlay Map) module - annotates screenshots with numbered element bounding boxes."""

import io
import logging

from PIL import Image, ImageDraw, ImageFont

from playwright.sync_api import Page

logger = logging.getLogger("vision_agent")

SELECTOR = (
    "a, button, input, select, textarea, "
    "[role='button'], [role='link'], [onclick]"
)
MAX_ELEMENTS = 50
MIN_SIZE = 5  # Skip elements narrower or shorter than this (px)


def generate_som_screenshot(page: Page) -> tuple[bytes, dict[int, dict]]:
    """Generate an annotated screenshot with numbered bounding boxes around interactive elements.

    Args:
        page: Playwright Page object.

    Returns:
        Tuple of (annotated_image_bytes, element_map) where:
            - annotated_image_bytes: PNG bytes of the screenshot with red rects and numbered labels.
            - element_map: {1: {tag, role, bbox, text_content}, 2: ...}

    Steps:
        1. Capture raw PNG screenshot from Playwright.
        2. Extract interactive elements via CSS selector.
        3. Draw red rectangles, corner circles, and white numbered labels on a Pillow image copy.
        4. Return annotated PNG bytes and element map.
    """
    # Step 1: Capture raw screenshot as PNG bytes
    raw_bytes = page.screenshot(full_page=False, encoding="binary")

    # Step 2: Extract interactive elements
    elements = page.query_selector_all(SELECTOR)

    element_map: dict[int, dict] = {}
    annotated = Image.open(io.BytesIO(raw_bytes)).copy()
    draw = ImageDraw.Draw(annotated)

    try:
        font = ImageFont.truetype("arial.ttf", 12)
    except OSError:
        try:
            font = ImageFont.truetype("consola.ttf", 12)
        except OSError:
            font = ImageFont.load_default()

    bold_font = font  # Use default; TrueType bold not available without external font files

    count = 0
    for idx, element in enumerate(elements):
        if count >= MAX_ELEMENTS:
            break

        bbox = element.bounding_box
        if bbox is None:
            continue

        x, y, width, height = (
            bbox["x"],
            bbox["y"],
            bbox["width"],
            bbox["height"],
        )

        # Skip off-viewport or too-small elements
        if width < MIN_SIZE or height < MIN_SIZE:
            continue

        # Get element attributes
        tag = element.evaluate("el => el.tagName.toLowerCase()")
        role = element.get_attribute("role") or ""
        text_content = (
            (element.inner_text() or "").strip()[:80]
        )

        element_id = count + 1
        element_map[element_id] = {
            "tag": tag,
            "role": role,
            "bbox": (x, y, width, height),
            "text_content": text_content,
        }

        # Step 4: Draw red rectangle
        draw.rectangle(
            [(x, y), (x + width, y + height)],
            outline="red",
            width=2,
        )

        # Draw filled red circle in top-left corner
        circle_radius = 8
        circle_center = (x + circle_radius, y + circle_radius)
        draw.ellipse(
            [
                circle_center[0] - circle_radius,
                circle_center[1] - circle_radius,
                circle_center[0] + circle_radius,
                circle_center[1] + circle_radius,
            ],
            fill="red",
            outline="red",
        )

        # Draw white number label inside circle
        label = str(element_id)
        # Estimate text bounds (fallback if getbbox not available)
        try:
            bbox_text = draw.textbbox((0, 0), label, font=bold_font)
            text_w = bbox_text[2] - bbox_text[0]
            text_h = bbox_text[3] - bbox_text[1]
        except AttributeError:
            text_w = len(label) * 6
            text_h = 12

        text_x = circle_center[0] - text_w / 2
        text_y = circle_center[1] - text_h / 2
        draw.text(
            (text_x, text_y),
            label,
            fill="white",
            font=bold_font,
        )

        # Log each element at DEBUG
        text_snippet = element_map[element_id]["text_content"][:50]
        logger.debug(
            f"SOM element {element_id}: tag={tag}, role={role}, "
            f"bbox=({x:.0f},{y:.0f},{width:.0f}x{height:.0f}), "
            f"text={text_snippet!r}"
        )

        count += 1

    logger.info(f"\U0001f50d SoM: found {len(element_map)} interactive elements")

    # Save annotated image to PNG bytes
    output = io.BytesIO()
    annotated.save(output, format="PNG")
    annotated_bytes = output.getvalue()

    return annotated_bytes, element_map