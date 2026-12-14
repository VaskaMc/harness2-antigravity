"""Tests for repository SEO, GitHub Pages metadata, CITATION.cff, and Apache-2.0 integrity."""

from __future__ import annotations

import json
import re
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    w, h = struct.unpack(">II", data[16:24])
    return int(w), int(h)


def test_site_index_seo_and_structured_data() -> None:
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    assert '<html lang="en">' in html
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in html
    assert '<link rel="canonical" href="https://vaskamc.github.io/harness2-antigravity/">' in html
    assert "<title>Harness² for Google Antigravity" in html
    assert '<meta name="description" content="' in html
    assert 'property="og:image" content="https://vaskamc.github.io/harness2-antigravity/social-preview.png"' in html
    assert 'property="og:image:width" content="1280"' in html
    assert 'property="og:image:height" content="640"' in html
    assert "<h1 " in html

    for img_tag in re.findall(r"<img\b[^>]*>", html):
        assert 'alt="' in img_tag

    m = re.search(
        r'<script type="application/ld\+json">\s*(.*?)\s*</script>',
        html,
        re.DOTALL,
    )
    assert m is not None
    ld = json.loads(m.group(1))
    graph = ld["@graph"]
    types = {item["@type"] for item in graph}
    assert {"SoftwareSourceCode", "FAQPage"} <= types

    faq = next(item for item in graph if item["@type"] == "FAQPage")
    for qa in faq["mainEntity"]:
        assert qa["name"] in html


def test_sitemap_and_robots_valid() -> None:
    sitemap_text = (ROOT / "site" / "sitemap.xml").read_text(encoding="utf-8")
    tree = ET.fromstring(sitemap_text)
    locs = [el.text for el in tree.iter() if el.tag.endswith("loc")]
    assert "https://vaskamc.github.io/harness2-antigravity/" in locs

    robots_text = (ROOT / "site" / "robots.txt").read_text(encoding="utf-8")
    assert "Allow: /" in robots_text
    assert "Sitemap: https://vaskamc.github.io/harness2-antigravity/sitemap.xml" in robots_text


def test_citation_readme_and_canonical_license() -> None:
    cff = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
    assert "cff-version: 1.2.0" in cff
    assert "license: Apache-2.0" in cff
    assert "https://github.com/VaskaMc/harness2-antigravity" in cff
    assert "2610.14224" in cff

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "Harness$^2$: Recursive Agent Harnessing for an Open World" in readme
    assert "Pfister, Tomas" in readme
    assert "Xu, ..." not in readme

    lic = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Apache License" in lic
    assert "Version 2.0, January 2004" in lic
    assert "cost of subtraction" not in lic
    assert "this Licensed" not in lic


def test_social_preview_png_dimensions() -> None:
    assert _png_size(ROOT / "assets" / "social-preview.png") == (1280, 640)
    assert _png_size(ROOT / "site" / "social-preview.png") == (1280, 640)
