"""
CNEST AutoEngage - robust template-aware poster renderer.

Designed specifically for:
  assets/templates/Template1.png
  assets/templates/Template2.png
  assets/templates/Template3.png
  assets/templates/Template4.png
  assets/templates/Template5.png

Public API is intentionally compatible with the existing main.py:
    PosterGenerator(...)
    select_template(last_template=None) -> str
    generate(template_name, category, poster_title, poster_body,
             date_str=None, source_name=None) -> Optional[str]

Design goals:
- choose only the five approved CNEST templates
- random template selection while avoiding an immediate repeat
- exact, template-specific safe zones
- strong visual hierarchy instead of a paragraph dump
- pixel-aware wrapping and automatic font fitting
- fill the available box gracefully without inventing facts
- light/dark theme handling
- robust Unicode cleanup for GitHub/Windows/Linux fonts
- safe overflow handling: shrink -> reduce secondary content -> compact layout
"""

from __future__ import annotations

import logging
import random
import re
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import pytz
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)


# -----------------------------------------------------------------------------
# Template configuration
# -----------------------------------------------------------------------------

APPROVED_TEMPLATES: Tuple[str, ...] = (
    "Template1.png",
    "Template2.png",
    "Template3.png",
    "Template4.png",
    "Template5.png",
)

# Coordinates are normalized to the final output image.
# content: main safe area for generated content.
# badge:   preferred category badge anchor (x, y).
# footer:  small date/source area inside the content frame.
# aux:     optional secondary box (template_04).
# accent:  renderer accent family.
# All five replacement artworks have LIGHT writing panels, even with dark surroundings.
# Bounds stay inside the white panel, away from clipped corners and neon borders.
TEMPLATE_PROFILES: Dict[str, dict] = {
    "Template1.png": {"content": (0.195, 0.315, 0.805, 0.735)},
    "Template2.png": {"content": (0.195, 0.285, 0.805, 0.650)},
    "Template3.png": {"content": (0.195, 0.285, 0.805, 0.670)},
    "Template4.png": {"content": (0.195, 0.315, 0.805, 0.735)},
    "Template5.png": {"content": (0.200, 0.325, 0.800, 0.645)},
}
for _profile in TEMPLATE_PROFILES.values():
    _x1, _y1, _x2, _y2 = _profile["content"]
    _profile.update(theme="light", accent="blue", title_lines=3, density="roomy",
                    light_cards=True, badge=(_x1, _y1),
                    footer=(_x1, _y2 - .03, _x2, _y2))


DEFAULT_PROFILE = TEMPLATE_PROFILES["Template1.png"]


# -----------------------------------------------------------------------------
# Text cleanup / parsing
# -----------------------------------------------------------------------------

_EMOJI_RE = re.compile(
    "["
    "\U0001F300-\U0001FAFF"
    "\U00002700-\U000027BF"
    "\U0001F1E6-\U0001F1FF"
    "]+",
    flags=re.UNICODE,
)


def _clean_text(value: Optional[str]) -> str:
    """Normalize punctuation and remove glyphs that commonly render as boxes."""
    if not value:
        return ""

    text = str(value)
    replacements = {
        "\u00a0": " ",
        "\u202f": " ",
        "\u2009": " ",
        "\u2010": "-",
        "\u2011": "-",
        "\u2012": "-",
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2022": "•",
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)

    # Keep readable punctuation, remove emoji pictographs that are unreliable
    # in server-side font stacks.
    text = _EMOJI_RE.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _split_sentences(text: str) -> List[str]:
    text = _clean_text(text)
    if not text:
        return []

    # Split on sentence punctuation first, then on semicolons / strong separators.
    parts = re.split(r"(?<=[.!?])\s+|\s*[;|]\s*", text)
    result: List[str] = []
    for part in parts:
        part = part.strip(" -•\t\r\n")
        if part:
            result.append(part)
    return result


def _extract_metric(title: str, body: str) -> Optional[str]:
    """Extract a concise high-impact number, if one exists."""
    text = f"{_clean_text(title)} {_clean_text(body)}"
    patterns = (
        r"(?:₹|\$|€|£)\s?\d[\d,.]*(?:\s?(?:K|M|Mn|B|Bn|Cr|Crore|Million|Billion))?",
        r"\b\d+(?:\.\d+)?\s?%",
        r"\b\d+(?:\.\d+)?x\b",
        r"\b\d+(?:\.\d+)?\s?(?:K|M|Mn|B|Bn|Cr|Crore|Million|Billion)\b",
    )
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            metric = _clean_text(match.group(0))
            if 1 <= len(metric) <= 18:
                return metric
    return None


def _extract_keywords(title: str, body: str, limit: int = 4) -> List[str]:
    """Extract simple display keywords from existing text; no new facts are created."""
    text = f"{_clean_text(title)} {_clean_text(body)}"
    words = re.findall(r"[A-Za-z][A-Za-z0-9+.-]{2,}", text)

    stop = {
        "the", "and", "for", "with", "that", "this", "from", "into", "your",
        "their", "they", "them", "are", "was", "were", "has", "have", "had",
        "will", "would", "about", "when", "where", "what", "why", "how", "who",
        "you", "our", "its", "not", "but", "can", "could", "should", "than",
        "more", "most", "very", "real", "people", "something", "startup",
        "startups", "student", "students", "cnest", "daily", "update",
    }

    seen = set()
    ranked: List[Tuple[int, str]] = []
    for word in words:
        key = word.lower().strip(".-")
        if len(key) < 4 or key in stop or key in seen:
            continue
        seen.add(key)
        # Prefer title terms and capitalized domain words.
        score = 0
        if re.search(rf"\b{re.escape(word)}\b", title, flags=re.IGNORECASE):
            score += 4
        if word[:1].isupper():
            score += 2
        if any(ch.isdigit() for ch in word):
            score += 1
        ranked.append((score, word.strip(".-")))

    ranked.sort(key=lambda item: (-item[0], item[1].lower()))
    return [word for _, word in ranked[:limit]]


# -----------------------------------------------------------------------------
# Font and pixel-fit helpers
# -----------------------------------------------------------------------------


def _font_candidates(bold: bool) -> Sequence[str]:
    if bold:
        return (
            "Poppins-Bold.ttf",
            "Inter-Bold.ttf",
            "Roboto-Bold.ttf",
            "Montserrat-Bold.ttf",
            "DejaVuSans-Bold.ttf",
            "arialbd.ttf",
            "calibrib.ttf",
        )
    return (
        "Poppins-Regular.ttf",
        "Inter-Regular.ttf",
        "Roboto-Regular.ttf",
        "Montserrat-Regular.ttf",
        "DejaVuSans.ttf",
        "arial.ttf",
        "calibri.ttf",
    )


def _load_font(font_dir: Path, size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for name in _font_candidates(bold):
        candidate = font_dir / name
        if candidate.exists():
            try:
                return ImageFont.truetype(str(candidate), size)
            except Exception:
                pass

    system_paths = (
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/calibrib.ttf" if bold else "C:/Windows/Fonts/calibri.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
        if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for path in system_paths:
        p = Path(path)
        if p.exists():
            try:
                return ImageFont.truetype(str(p), size)
            except Exception:
                pass

    logger.warning("No TrueType font found; falling back to PIL default")
    return ImageFont.load_default()


def _text_width(draw: ImageDraw.ImageDraw, text: str, font) -> int:
    if not text:
        return 0
    bb = draw.textbbox((0, 0), text, font=font)
    return bb[2] - bb[0]


def _line_height(draw: ImageDraw.ImageDraw, font) -> int:
    bb = draw.textbbox((0, 0), "Ag", font=font)
    return max(1, bb[3] - bb[1])


def _break_long_word(draw: ImageDraw.ImageDraw, word: str, font, max_width: int) -> List[str]:
    pieces: List[str] = []
    current = ""
    for char in word:
        trial = current + char
        if current and _text_width(draw, trial, font) > max_width:
            pieces.append(current)
            current = char
        else:
            current = trial
    if current:
        pieces.append(current)
    return pieces or [word]


def _wrap_pixels(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> List[str]:
    text = _clean_text(text)
    if not text:
        return []

    words: List[str] = []
    for word in text.split():
        if _text_width(draw, word, font) > max_width:
            words.extend(_break_long_word(draw, word, font, max_width))
        else:
            words.append(word)

    lines: List[str] = []
    current = ""
    for word in words:
        trial = word if not current else f"{current} {word}"
        if not current or _text_width(draw, trial, font) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _ellipsis_line(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> str:
    text = text.rstrip()
    if _text_width(draw, text, font) <= max_width:
        return text
    while text and _text_width(draw, text + "...", font) > max_width:
        text = text[:-1].rstrip()
    return (text + "...") if text else "..."


def _enforce_block_height(
    draw: ImageDraw.ImageDraw,
    lines: List[str],
    font,
    max_width: int,
    max_height: int,
    spacing: int = 6,
) -> List[str]:
    """Trim visible lines so a block never spills outside its card."""
    if not lines:
        return []

    line_h = _line_height(draw, font)
    per_line = line_h + spacing
    if per_line <= 0:
        return lines

    max_lines = max(1, (max_height + spacing) // per_line)
    if len(lines) <= max_lines:
        return lines

    clipped = list(lines[:max_lines])
    last = clipped[-1].rstrip('. ')
    while last and _text_width(draw, last + '...', font) > max_width:
        last = last[:-1].rstrip()
    clipped[-1] = (last + '...') if last else '...'
    return clipped


def _fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_dir: Path,
    max_width: int,
    max_height: int,
    start_size: int,
    min_size: int,
    bold: bool,
    max_lines: Optional[int] = None,
    spacing: int = 6,
) -> Tuple[List[str], ImageFont.FreeTypeFont, int]:
    """Return pixel-wrapped lines, fitted font, and rendered height."""
    text = _clean_text(text)

    for size in range(start_size, min_size - 1, -2):
        font = _load_font(font_dir, size, bold=bold)
        lines = _wrap_pixels(draw, text, font, max_width)
        if max_lines is not None and len(lines) > max_lines:
            continue
        if not lines:
            return [], font, 0

        line_h = _line_height(draw, font)
        height = line_h * len(lines) + spacing * max(0, len(lines) - 1)
        if height <= max_height:
            return lines, font, height

    font = _load_font(font_dir, min_size, bold=bold)
    lines = _wrap_pixels(draw, text, font, max_width)
    if max_lines is not None and len(lines) > max_lines:
        lines = lines[:max_lines]
        if lines:
            lines[-1] = _ellipsis_line(draw, lines[-1], font, max_width)
    line_h = _line_height(draw, font)
    height = line_h * len(lines) + spacing * max(0, len(lines) - 1)
    return lines, font, height


def _draw_lines(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    lines: Iterable[str],
    font,
    fill,
    spacing: int = 6,
    shadow=None,
) -> int:
    """Draw lines and return resulting bottom y."""
    line_h = _line_height(draw, font)
    cursor = y
    for line in lines:
        if shadow:
            draw.text((x + 2, cursor + 2), line, font=font, fill=shadow)
        draw.text((x, cursor), line, font=font, fill=fill)
        cursor += line_h + spacing
    return cursor - spacing if cursor > y else y


# -----------------------------------------------------------------------------
# Drawing primitives
# -----------------------------------------------------------------------------


def _rounded_card(draw, rect, radius, fill, outline=None, width=1):
    draw.rounded_rectangle(rect, radius=radius, fill=fill, outline=outline, width=width)


def _theme(profile: dict) -> dict:
    accent_name = profile.get("accent", "blue")
    dark = profile.get("theme") == "dark"

    accents = {
        "blue": (15, 105, 205, 255),
        "teal": (0, 138, 150, 255),
        "orange": (247, 92, 28, 255),
    }
    accent = accents.get(accent_name, accents["blue"])

    if dark:
        return {
            "headline": (255, 250, 244, 255),
            "strong": (255, 238, 220, 255),
            "body": (231, 235, 240, 255),
            "muted": (192, 199, 210, 255),
            "accent": accent,
            "badge_text": (255, 255, 255, 255),
            "card": (22, 29, 46, 186),
            "card_strong": (30, 38, 56, 214),
            "card_outline": (*accent[:3], 95),
            "shadow": (0, 0, 0, 135),
            "chip": (*accent[:3], 52),
            "chip_text": (255, 247, 240, 255),
            "light_card_fill": (247, 247, 248, 238),
            "light_card_fill_strong": (250, 250, 251, 244),
            "light_card_outline": (*accent[:3], 82),
            "light_card_text": (36, 42, 54, 255),
            "light_card_text_strong": (22, 28, 38, 255),
            "light_card_muted": (96, 104, 116, 255),
            "light_chip_fill": (*accent[:3], 38),
            "light_chip_text": (76, 36, 18, 255) if accent_name == "orange" else (24, 56, 84, 255),
        }

    return {
        "headline": (17, 39, 88, 255),
        "strong": (20, 54, 99, 255),
        "body": (46, 68, 98, 255),
        "muted": (88, 107, 131, 255),
        "accent": accent,
        "badge_text": (255, 255, 255, 255),
        "card": (255, 255, 255, 150),
        "card_strong": (255, 255, 255, 190),
        "card_outline": (*accent[:3], 55),
        "shadow": None,
        "chip": (*accent[:3], 24),
        "chip_text": (26, 56, 92, 255),
        "light_card_fill": (255, 255, 255, 180),
        "light_card_fill_strong": (255, 255, 255, 210),
        "light_card_outline": (*accent[:3], 62),
        "light_card_text": (43, 55, 73, 255),
        "light_card_text_strong": (22, 41, 68, 255),
        "light_card_muted": (82, 96, 118, 255),
        "light_chip_fill": (*accent[:3], 24),
        "light_chip_text": (26, 56, 92, 255),
    }


def _component_palette(profile: dict, colors: dict) -> dict:
    light_cards = bool(profile.get("light_cards", False))
    if light_cards:
        return {
            "card_fill": colors["light_card_fill"],
            "card_fill_strong": colors["light_card_fill_strong"],
            "card_outline": colors["light_card_outline"],
            "label": colors["accent"],
            "text": colors["light_card_text"],
            "text_strong": colors["light_card_text_strong"],
            "muted": colors["light_card_muted"],
            "shadow": None,
            "chip_fill": colors["light_chip_fill"],
            "chip_text": colors["light_chip_text"],
        }
    return {
        "card_fill": colors["card"],
        "card_fill_strong": colors["card_strong"],
        "card_outline": colors["card_outline"],
        "label": colors["accent"],
        "text": colors["body"],
        "text_strong": colors["strong"],
        "muted": colors["muted"],
        "shadow": colors.get("shadow"),
        "chip_fill": colors["chip"],
        "chip_text": colors["chip_text"],
    }


# -----------------------------------------------------------------------------
# Main generator
# -----------------------------------------------------------------------------


class PosterGenerator:
    """Render CNEST content into the five approved branded templates."""

    def __init__(
        self,
        template_dir: str,
        font_dir: str,
        output_dir: str,
        width: int = 1080,
        height: int = 1350,
    ):
        self.template_dir = Path(template_dir)
        self.font_dir = Path(font_dir)
        self.output_dir = Path(output_dir)
        self.width = int(width)
        self.height = int(height)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def select_template(self, last_template: Optional[str] = None) -> str:
        """
        Randomly choose from the five approved templates while avoiding an
        immediate repeat. The last-template value is already persisted by the
        existing Firebase pipeline, so this works across GitHub Action runs.
        """
        available = [
            name for name in APPROVED_TEMPLATES
            if (self.template_dir / name).exists()
        ]
        if not available:
            raise RuntimeError(
                f"No approved templates found in {self.template_dir}. "
                f"Expected: {', '.join(APPROVED_TEMPLATES)}"
            )

        choices = [name for name in available if name != last_template]
        if not choices:
            choices = available

        chosen = random.SystemRandom().choice(choices)
        logger.info("Template randomly selected: %s", chosen)
        return chosen

    def generate(
        self,
        template_name: str,
        category: str,
        poster_title: str,
        poster_body: str,
        date_str: Optional[str] = None,
        source_name: Optional[str] = None,
    ) -> Optional[str]:
        """Generate one poster. Returns output path, or None on failure."""
        try:
            return self._render(
                template_name=template_name,
                category=category,
                poster_title=poster_title,
                poster_body=poster_body,
                date_str=date_str,
                source_name=source_name,
            )
        except Exception as exc:
            logger.error("Poster generation failed: %s", exc, exc_info=True)
            return None

    # ------------------------------------------------------------------
    # Layout
    # ------------------------------------------------------------------

    def _render(
        self,
        template_name: str,
        category: str,
        poster_title: str,
        poster_body: str,
        date_str: Optional[str],
        source_name: Optional[str],
    ) -> str:
        if template_name not in APPROVED_TEMPLATES:
            raise ValueError(
                f"Unsupported template '{template_name}'. "
                f"Use one of: {', '.join(APPROVED_TEMPLATES)}"
            )

        template_path = self.template_dir / template_name
        if not template_path.exists():
            raise FileNotFoundError(f"Template not found: {template_path}")

        profile = TEMPLATE_PROFILES.get(template_name, DEFAULT_PROFILE)
        colors = _theme(profile)
        components = _component_palette(profile, colors)

        img = Image.open(template_path).convert("RGBA")
        # Preserve source aspect ratio: Templates 1/4 are 4:5, 2/3/5 are 2:3.
        # Configured width controls resolution; height follows the artwork.
        self.height = round(self.width * img.height / img.width)
        img = img.resize((self.width, self.height), Image.Resampling.LANCZOS)
        draw = ImageDraw.Draw(img, "RGBA")

        title = _clean_text(poster_title)
        body = _clean_text(poster_body)
        if category == "STARTUP_TERM":
            return self._render_term(img, profile, colors, title, body, date_str)
        category_text = _clean_text(category.replace("_", " ")) or "CNEST UPDATE"
        source = _clean_text(source_name or "")

        if not title:
            title = "CNEST Daily Update"
        if not body:
            body = "A concise update for the CNEST community."

        if not date_str:
            ist = pytz.timezone("Asia/Kolkata")
            date_str = datetime.now(ist).strftime("%d %B %Y")
        date_str = _clean_text(date_str)

        x1, y1, x2, y2 = self._rect(profile["content"])
        content_w = x2 - x1
        content_h = y2 - y1

        # Padding is template-aware and scales with the output dimensions.
        pad_x = max(30, int(content_w * 0.045))
        pad_top = max(28, int(content_h * 0.045))
        pad_bottom = max(25, int(content_h * 0.040))
        inner_x1 = x1 + pad_x
        inner_x2 = x2 - pad_x
        inner_w = inner_x2 - inner_x1

        # Template 04 has a separate lower strip for metadata/chips.
        aux_rect = self._rect(profile["aux"]) if profile.get("aux") else None

        # Badge floats at the upper-left edge of the content zone.
        self._draw_category_badge(
            draw=draw,
            profile=profile,
            colors=colors,
            category=category_text,
        )

        # Reserve footer area before calculating the main layout.
        footer_rect = self._rect(profile["footer"])
        main_bottom = min(y2 - pad_bottom, footer_rect[1] - 10)
        cursor_y = y1 + pad_top

        # --------------------------------------------------------------
        # 1) Headline
        # --------------------------------------------------------------
        title_max_h = int(content_h * (0.25 if profile["density"] == "compact" else 0.28))
        title_start = 58 if profile["density"] == "roomy" else 54
        if template_name == "Template5.png":
            title_start = 48

        title_lines, title_font, title_h = _fit_text(
            draw=draw,
            text=title,
            font_dir=self.font_dir,
            max_width=inner_w,
            max_height=title_max_h,
            start_size=title_start,
            min_size=30,
            bold=True,
            max_lines=int(profile.get("title_lines", 3)),
            spacing=8,
        )
        cursor_y = _draw_lines(
            draw, inner_x1, cursor_y, title_lines, title_font,
            colors["headline"], spacing=8, shadow=colors.get("shadow")
        ) + 18

        # Accent bar gives every template a clean visual break.
        bar_w = min(int(inner_w * 0.28), 220)
        draw.rounded_rectangle(
            [inner_x1, cursor_y, inner_x1 + bar_w, cursor_y + 7],
            radius=4,
            fill=colors["accent"],
        )
        cursor_y += 24

        # --------------------------------------------------------------
        # 2) Understand available body content
        # --------------------------------------------------------------
        sentences = _split_sentences(body)
        if not sentences:
            sentences = [body]

        lead = sentences[0]
        detail_sentences = sentences[1:4]
        metric = _extract_metric(title, body)
        keywords = _extract_keywords(title, body, limit=4)

        # Main body vertical budget, excluding footer.
        remaining_h = max(100, main_bottom - cursor_y)

        # Compact dark templates need tighter information density.
        if profile["density"] == "compact":
            lead_start_size = 30
            body_start_size = 24
            card_pad = 18
        elif profile["density"] == "balanced":
            lead_start_size = 31
            body_start_size = 25
            card_pad = 20
        else:
            lead_start_size = 33
            body_start_size = 26
            card_pad = 22

        # --------------------------------------------------------------
        # 3) Metric + quick take row (or full-width quick take)
        # --------------------------------------------------------------
        row_gap = 18
        metric_w = 0
        if metric:
            metric_probe_font = _load_font(
                self.font_dir,
                42 if profile["density"] != "compact" else 38,
                bold=True,
            )
            metric_label_font = _load_font(self.font_dir, 15, bold=True)
            metric_content_w = max(
                _text_width(draw, metric, metric_probe_font),
                _text_width(draw, "KEY NUMBER", metric_label_font),
            )
            metric_min_w = 168 if profile["theme"] == "light" else 172
            metric_max_w = int(inner_w * (0.24 if profile["density"] == "roomy" else 0.27))
            metric_w = max(metric_min_w, min(metric_max_w, metric_content_w + 70))

        lead_x = inner_x1 + (metric_w + row_gap if metric else 0)
        lead_w = inner_w - (metric_w + row_gap if metric else 0)

        # Estimate a reasonable first-card height from the content.
        lead_lines, lead_font, lead_h = _fit_text(
            draw=draw,
            text=lead,
            font_dir=self.font_dir,
            max_width=max(120, lead_w - card_pad * 2),
            max_height=min(220, int(remaining_h * (0.42 if profile["density"] == "roomy" else 0.36))),
            start_size=lead_start_size,
            min_size=19 if profile["density"] == "roomy" else 20,
            bold=True,
            max_lines=5 if profile["density"] == "roomy" else 4,
            spacing=6,
        )
        quick_label_font = _load_font(self.font_dir, 17, bold=True)
        quick_label_h = _line_height(draw, quick_label_font)
        card_h = max(118 if profile["density"] == "roomy" else 112, lead_h + quick_label_h + card_pad * 2 + 20)
        card_h = min(card_h, 220 if profile["density"] == "roomy" else (196 if profile["density"] == "balanced" else 172))

        if metric:
            self._draw_metric_card(
                draw, inner_x1, cursor_y, metric_w, card_h,
                metric, colors, profile, components
            )

        self._draw_quick_take_card(
            draw=draw,
            x=lead_x,
            y=cursor_y,
            w=lead_w,
            h=card_h,
            label_font=quick_label_font,
            lead_lines=lead_lines,
            lead_font=lead_font,
            colors=colors,
            components=components,
            padding=card_pad,
        )
        cursor_y += card_h + 18

        # --------------------------------------------------------------
        # 4) Key points (existing sentences only, never invented)
        # --------------------------------------------------------------
        remaining_h = max(0, main_bottom - cursor_y)
        if detail_sentences and remaining_h >= 100:
            label_font = _load_font(self.font_dir, 18, bold=True)
            draw.text((inner_x1, cursor_y), "KEY POINTS", font=label_font, fill=colors["accent"])
            cursor_y += _line_height(draw, label_font) + 12

            # Render each existing sentence as a compact insight card. This
            # uses the available box more confidently without inventing copy.
            n_points = min(3, len(detail_sentences))
            available = max(0, main_bottom - cursor_y)
            gap = 12
            card_h = int((available - gap * max(0, n_points - 1)) / max(1, n_points))
            card_h = max(58, min(card_h, 105 if profile["density"] != "compact" else 82))

            points_drawn = 0
            for idx, sentence in enumerate(detail_sentences[:n_points], 1):
                available = main_bottom - cursor_y
                if available < 52:
                    break
                h = min(card_h, available)

                _rounded_card(
                    draw,
                    [inner_x1, cursor_y, inner_x2, cursor_y + h],
                    radius=14,
                    fill=components["card_fill"],
                    outline=components["card_outline"],
                    width=1,
                )

                # Small numbered marker.
                marker_r = 17
                marker_x = inner_x1 + 16
                marker_y = cursor_y + 16
                draw.ellipse(
                    [marker_x, marker_y, marker_x + marker_r * 2, marker_y + marker_r * 2],
                    fill=colors["accent"],
                )
                num_font = _load_font(self.font_dir, 15, bold=True)
                num = f"{idx:02d}"
                nb = draw.textbbox((0, 0), num, font=num_font)
                draw.text(
                    (
                        marker_x + marker_r - (nb[2] - nb[0]) / 2,
                        marker_y + marker_r - (nb[3] - nb[1]) / 2 - 1,
                    ),
                    num,
                    font=num_font,
                    fill=colors["badge_text"],
                )

                text_x = marker_x + marker_r * 2 + 14
                text_w = inner_x2 - text_x - 14
                lines, point_font, _ = _fit_text(
                    draw=draw,
                    text=sentence,
                    font_dir=self.font_dir,
                    max_width=text_w,
                    max_height=h - 20,
                    start_size=body_start_size,
                    min_size=18,
                    bold=False,
                    max_lines=3,
                    spacing=5,
                )
                point_h = _line_height(draw, point_font) * len(lines) + 5 * max(0, len(lines) - 1)
                text_y = cursor_y + max(10, int((h - point_h) / 2))
                _draw_lines(
                    draw, text_x, text_y, lines, point_font,
                    components["text"], spacing=5, shadow=components.get("shadow")
                )

                cursor_y += h + gap
                points_drawn += 1

            if points_drawn:
                cursor_y -= gap

        # --------------------------------------------------------------
        # 5) Fill leftover space intelligently with extracted topic chips
        # --------------------------------------------------------------
        available_for_chips = main_bottom - cursor_y
        if keywords and available_for_chips >= 54:
            chip_y = max(cursor_y + 4, main_bottom - 48)
            if chip_y + 40 <= main_bottom:
                self._draw_keyword_chips(
                    draw, inner_x1, chip_y, inner_w,
                    keywords, colors, components
                )

        # --------------------------------------------------------------
        # 6) Footer / template_04 auxiliary strip
        # --------------------------------------------------------------
        if aux_rect:
            self._draw_aux_footer(
                draw=draw,
                rect=aux_rect,
                date_str=date_str,
                source=source,
                keywords=keywords,
                colors=colors,
                components=components,
            )
        else:
            self._draw_footer(
                draw=draw,
                rect=footer_rect,
                date_str=date_str,
                source=source,
                colors=colors,
                components=components,
            )

        # --------------------------------------------------------------
        # Save
        # --------------------------------------------------------------
        safe_date = re.sub(r"[^A-Za-z0-9-]+", "-", date_str).strip("-") or "cnest"
        out_name = f"{safe_date}-cnest-update.png"
        out_path = self.output_dir / out_name
        img.convert("RGB").save(str(out_path), "PNG", optimize=True)
        logger.info("Poster saved: %s", out_path)
        return str(out_path)

    # ------------------------------------------------------------------
    # Component renderers
    # ------------------------------------------------------------------

    def _render_term(self, img, profile, colors, title, meaning, date_str):
        """Render a complete definition inside the measured white writing panel."""
        draw = ImageDraw.Draw(img, "RGBA")
        x1, y1, x2, y2 = self._rect(profile["content"])
        width, height = x2 - x1, y2 - y1
        scale = self.width / 1080
        spacing = max(5, round(12 * scale))
        label_font = _load_font(self.font_dir, round(23 * scale), bold=True)
        meaning_label_font = _load_font(self.font_dir, round(22 * scale), bold=True)
        # Measure the whole block; shrink together rather than clipping a definition.
        for factor in (1.0, .95, .90, .85, .80, .75, .70):
            title_font = _load_font(self.font_dir, round(78 * scale * factor), bold=True)
            body_font = _load_font(self.font_dir, round(42 * scale * factor))
            title_lines = _wrap_pixels(draw, title, title_font, width)
            body_lines = _wrap_pixels(draw, meaning, body_font, width)
            title_h = len(title_lines) * (_line_height(draw, title_font) + spacing) - spacing
            body_h = len(body_lines) * (_line_height(draw, body_font) + spacing) - spacing
            gap = round(30 * scale * factor)
            label_h = _line_height(draw, label_font)
            meaning_label_h = _line_height(draw, meaning_label_font)
            total = label_h + title_h + body_h + meaning_label_h + gap * 4 + round(6 * scale)
            if total <= height and len(title_lines) <= 3:
                break
        else:
            raise ValueError("Word and definition do not fit the template safely; shorten the text.")

        y = y1 + (height - total) // 2
        # Anchor on the actual visible glyph bounds so every pixel stays in the safe zone.
        def write_lines(lines, font, color):
            nonlocal y
            for line in lines:
                bbox = draw.textbbox((0, 0), line, font=font)
                draw.text((x1 - bbox[0], y - bbox[1]), line, font=font, fill=color)
                y += _line_height(draw, font) + spacing
            y -= spacing

        write_lines(["STARTUP WORD OF THE DAY"], label_font, colors["accent"])
        y += gap
        write_lines(title_lines, title_font, colors["headline"])
        y += gap
        bar_h = max(3, round(6 * scale))
        draw.rounded_rectangle((x1, y, x1 + round(100 * scale), y + bar_h), radius=3, fill=colors["accent"])
        draw.rounded_rectangle((x1 + round(108 * scale), y, x1 + round(145 * scale), y + bar_h), radius=3, fill=(247, 130, 35, 255))
        y += bar_h + gap
        write_lines(["WHAT IT MEANS"], meaning_label_font, colors["accent"])
        y += gap
        write_lines(body_lines, body_font, colors["body"])
        safe_date = re.sub(r"[^A-Za-z0-9-]+", "-", date_str or "preview")
        out = self.output_dir / f"{safe_date}-cnest-update.png"
        img.convert("RGB").save(out, "PNG", optimize=True)
        return str(out)

    def _draw_category_badge(self, draw, profile, colors, category: str) -> None:
        bx = int(profile["badge"][0] * self.width)
        by = int(profile["badge"][1] * self.height)
        font = _load_font(self.font_dir, 23, bold=True)

        # Guarantee badge fits even with a long category.
        display = category
        max_badge_w = int(self.width * 0.42)
        while len(display) > 8 and _text_width(draw, display, font) + 34 > max_badge_w:
            display = display[:-1].rstrip()
        if display != category:
            display = display.rstrip(" -") + "..."

        text_w = _text_width(draw, display, font)
        line_h = _line_height(draw, font)
        rect = [bx, by, bx + text_w + 34, by + line_h + 18]
        _rounded_card(draw, rect, 10, colors["accent"])
        draw.text((bx + 17, by + 8), display, font=font, fill=colors["badge_text"])

    def _draw_metric_card(self, draw, x, y, w, h, metric, colors, profile, components) -> None:
        _rounded_card(
            draw,
            [x, y, x + w, y + h],
            radius=18,
            fill=components["card_fill_strong"],
            outline=components["card_outline"],
            width=2,
        )
        label_font = _load_font(self.font_dir, 15, bold=True)
        label_y = y + 14
        metric_start = 44 if w <= 190 else 40
        metric_lines, metric_font, metric_h = _fit_text(
            draw=draw,
            text=metric,
            font_dir=self.font_dir,
            max_width=w - 28,
            max_height=h - 58,
            start_size=metric_start,
            min_size=24,
            bold=True,
            max_lines=1,
            spacing=2,
        )
        metric_lines = _enforce_block_height(draw, metric_lines, metric_font, w - 28, h - 58, spacing=2)
        draw.text((x + 15, label_y), "KEY NUMBER", font=label_font, fill=components["label"])
        content_top = label_y + _line_height(draw, label_font) + 12
        line_h = _line_height(draw, metric_font)
        rendered_h = line_h * len(metric_lines) + 2 * max(0, len(metric_lines) - 1)
        available_h = max(10, h - (content_top - y) - 14)
        metric_y = content_top + max(0, int((available_h - rendered_h) / 2) - 2)
        _draw_lines(
            draw, x + 15, metric_y, metric_lines, metric_font,
            components["text_strong"], spacing=2, shadow=components.get("shadow")
        )

    def _draw_quick_take_card(
        self, draw, x, y, w, h, label_font, lead_lines, lead_font, colors, components, padding
    ) -> None:
        _rounded_card(
            draw,
            [x, y, x + w, y + h],
            radius=18,
            fill=components["card_fill"],
            outline=components["card_outline"],
            width=2,
        )
        draw.text((x + padding, y + padding - 2), "QUICK TAKE", font=label_font, fill=components["label"])
        lead_y = y + padding + _line_height(draw, label_font) + 10
        available_h = h - (lead_y - y) - padding - 6
        visible_lines = _enforce_block_height(
            draw,
            list(lead_lines),
            lead_font,
            max(40, w - padding * 2),
            max(20, available_h),
            spacing=6,
        )
        _draw_lines(
            draw, x + padding, lead_y, visible_lines, lead_font,
            components["text_strong"], spacing=6, shadow=components.get("shadow")
        )

    def _draw_keyword_chips(self, draw, x, y, max_w, keywords, colors, components) -> None:
        font = _load_font(self.font_dir, 16, bold=True)
        cursor_x = x
        chip_h = _line_height(draw, font) + 14
        for keyword in keywords:
            keyword = _clean_text(keyword)
            if not keyword:
                continue
            chip_w = _text_width(draw, keyword, font) + 24
            if cursor_x + chip_w > x + max_w:
                break
            _rounded_card(
                draw,
                [cursor_x, y, cursor_x + chip_w, y + chip_h],
                radius=chip_h // 2,
                fill=components["chip_fill"],
                outline=components["card_outline"],
                width=1,
            )
            draw.text((cursor_x + 12, y + 7), keyword, font=font, fill=components["chip_text"])
            cursor_x += chip_w + 10

    def _draw_footer(self, draw, rect, date_str, source, colors, components) -> None:
        # date_str is intentionally retained in the public/internal interface
        # for compatibility, but dates are no longer printed on posters.
        x1, y1, x2, y2 = rect
        source_font = _load_font(self.font_dir, 18, bold=True)

        source = _clean_text(source)

        if source:
            original_source = source
            source_w = _text_width(draw, source, source_font)
            max_source_w = x2 - x1 - int((x2 - x1) * 0.36)
            truncated = False
            while len(source) > 5 and source_w > max_source_w:
                truncated = True
                source = source[:-1].rstrip()
                source_w = _text_width(draw, source + "...", source_font)
            if source_w > max_source_w:
                source = "Source"
                source_w = _text_width(draw, source, source_font)
            elif truncated or source != original_source:
                source += "..."
                source_w = _text_width(draw, source, source_font)
            draw.text((x2 - source_w, y1 + 6), source, font=source_font, fill=components["muted"])

    def _draw_aux_footer(self, draw, rect, date_str, source, keywords, colors, components) -> None:
        x1, y1, x2, y2 = rect
        pad = 16
        _rounded_card(
            draw,
            [x1 + 4, y1 + 6, x2 - 4, y2 - 6],
            radius=16,
            fill=components["card_fill_strong"],
            outline=components["card_outline"],
            width=1,
        )

        label_font = _load_font(self.font_dir, 15, bold=True)
        meta_font = _load_font(self.font_dir, 17, bold=False)
        draw.text((x1 + pad, y1 + 17), "CNEST SNAPSHOT", font=label_font, fill=components["label"])

        # Keep the source for credibility, but do not print the date.
        meta = _clean_text(source)
        meta_lines, fitted, _ = _fit_text(
            draw, meta, self.font_dir,
            max_width=(x2 - x1) - pad * 2,
            max_height=35,
            start_size=17,
            min_size=14,
            bold=False,
            max_lines=1,
            spacing=2,
        )
        _draw_lines(draw, x1 + pad, y1 + 40, meta_lines, fitted, components["muted"], spacing=2)

        if keywords:
            self._draw_keyword_chips(
                draw,
                x1 + pad,
                y2 - 38,
                (x2 - x1) - pad * 2,
                keywords[:3],
                colors,
                components,
            )

    # ------------------------------------------------------------------
    # Geometry
    # ------------------------------------------------------------------

    def _rect(self, normalized: Tuple[float, float, float, float]) -> Tuple[int, int, int, int]:
        return (
            int(normalized[0] * self.width),
            int(normalized[1] * self.height),
            int(normalized[2] * self.width),
            int(normalized[3] * self.height),
        )
