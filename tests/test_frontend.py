"""Static checks of the web UI: colour contrast and references between markup, styles and scripts."""
import re

import pytest
from helpers import ROOT

STATIC = ROOT / "static"
CSS = (STATIC / "app.css").read_text("utf-8")
HTML = (STATIC / "index.html").read_text("utf-8")
SCRIPTS = {path.name: path.read_text("utf-8") for path in STATIC.glob("*.js")}
EVERYTHING = HTML + "".join(SCRIPTS.values())
HEX = r"--([\w-]+):\s*(#[0-9A-Fa-f]{6})"


def colours(selector: str) -> dict[str, str]:
    match = re.search(re.escape(selector) + r"\s*\{(.*?)\}", CSS, re.S)
    assert match, f"missing rule {selector}"
    return dict(re.findall(HEX, match.group(1)))


LIGHT, DARK = colours(":root"), colours(':root[data-theme="dark"]')


def contrast(first: str, second: str) -> float:
    def luminance(colour):
        channels = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("theme", [LIGHT, DARK], ids=["light", "dark"])
def test_text_meets_wcag_aa(theme):
    text = ("text", "muted", "link", "bad")
    pairs = [(colour, surface) for colour in text for surface in ("paper", "side", "selected")]
    pairs += [("text", "hover"), ("muted", "hover"), ("on-action", "action")]
    assert not [pair for pair in pairs if contrast(theme[pair[0]], theme[pair[1]]) < 4.5]


@pytest.mark.parametrize("theme", [LIGHT, DARK], ids=["light", "dark"])
def test_control_borders_and_status_marks_are_visible(theme):
    assert not [name for name in ("edge", "good", "warn", "bad") if contrast(theme[name], theme["paper"]) < 3]


def test_system_dark_theme_matches_the_explicit_one():
    assert colours(':root:not([data-theme="light"])') == DARK


def test_every_icon_exists():
    defined = set(re.findall(r'<symbol id="i-([\w-]+)"', HTML))
    used = set(re.findall(r'#i-([a-z]+)"', EVERYTHING)) | set(re.findall(r'icon\("([\w-]+)"\)', EVERYTHING)) | {"auto", "sun", "moon"}
    assert used <= defined


def test_every_element_a_script_looks_up_exists():
    ids = set(re.findall(r'\bid="([\w-]+)"', EVERYTHING))
    wanted = {name for script in SCRIPTS.values() for name in re.findall(r'\$\([`"]#([\w-]+)(?!\$|[\w-])', script)}
    assert wanted and wanted <= ids


def test_labels_and_references_point_at_real_elements():
    ids = re.findall(r'\bid="([\w-]+)"', HTML)
    assert len(ids) == len(set(ids))
    references = re.findall(r'\b(?:for|aria-labelledby|aria-controls)="([\w-]+)"', HTML)
    references += " ".join(re.findall(r'aria-describedby="([\w -]+)"', HTML)).split()
    assert set(references) <= set(ids)


def test_page_needs_no_inline_script():
    """The content security policy blocks inline scripts and event handler attributes."""
    assert all("src=" in tag for tag in re.findall(r"<script[^>]*>", HTML))
    assert not re.search(r'<[a-z][^>]*\son[a-z]+="', EVERYTHING)
