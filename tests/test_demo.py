"""Slice C demo checks: self-contained, labelled, wired-up controls."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = ROOT / "index.html"
WEB_INDEX = ROOT / "web" / "index.html"
WEB_JS = ROOT / "web" / "chorus.js"

KEY_IDS = [
    "chorus-canvas", "loading", "r-meter", "r-value", "quorum-status",
    "cluster-count", "tick-count", "coupling", "coupling-value",
    "partition-btn", "heal-btn", "churn-btn", "pause-btn", "reset-btn",
    "status-line",
]


class TestDemoFiles(unittest.TestCase):
    def test_files_exist(self):
        for path in (INDEX, WEB_INDEX, WEB_JS):
            self.assertTrue(path.is_file(), f"missing {path}")

    def test_root_redirects_to_web(self):
        html = INDEX.read_text(encoding="utf-8")
        self.assertIn('url=web/', html)
        self.assertIn('href="web/"', html)

    def test_no_external_resources(self):
        for path in (INDEX, WEB_INDEX, WEB_JS):
            text = path.read_text(encoding="utf-8")
            self.assertNotRegex(text, r"https?://", f"external URL in {path}")
            self.assertNotRegex(text, r'(?:src|href)\s*=\s*"//', f"protocol-relative URL in {path}")
            self.assertNotRegex(text, r"@import|url\(\s*['\"]?https?", f"external CSS in {path}")

    def test_simulation_labelled(self):
        html = WEB_INDEX.read_text(encoding="utf-8").lower()
        self.assertIn("in-browser simulation", html)
        self.assertIn("mirrors the python core qualitatively", html)
        js = WEB_JS.read_text(encoding="utf-8").lower()
        self.assertIn("in-browser simulation", js)

    def test_key_ids_present_and_wired(self):
        html = WEB_INDEX.read_text(encoding="utf-8")
        js = WEB_JS.read_text(encoding="utf-8")
        for element_id in KEY_IDS:
            self.assertIn(f'id="{element_id}"', html, f"missing #{element_id}")
        for element_id in ("chorus-canvas", "r-meter", "quorum-status",
                           "coupling", "partition-btn", "heal-btn",
                           "churn-btn", "pause-btn", "reset-btn"):
            self.assertIn(f'"{element_id}"', js, f"#{element_id} not wired in chorus.js")

    def test_accessibility_hooks(self):
        html = WEB_INDEX.read_text(encoding="utf-8")
        self.assertIn('aria-live="polite"', html)          # quorum changes announced
        self.assertIn("prefers-reduced-motion", html)      # CSS side
        self.assertIn('tabindex="0"', html)                # canvas keyboard focus
        js = WEB_JS.read_text(encoding="utf-8")
        self.assertIn("prefers-reduced-motion", js)        # JS starts paused
        self.assertIn("split-brain", html.lower())         # status in words
        self.assertIn("Quorum:", js)                       # quorum in words, not colour

    def test_no_emoji_icons(self):
        for path in (WEB_INDEX, WEB_JS):
            text = path.read_text(encoding="utf-8")
            emoji = [c for c in text if ord(c) > 0x1F000]
            self.assertEqual(emoji, [], f"emoji in {path}: {emoji}")

    def test_kuramoto_and_quorum_constants(self):
        js = WEB_JS.read_text(encoding="utf-8")
        self.assertRegex(js, r"Math\.sin\(field\.psi - f\.theta\)")  # Kuramoto coupling
        self.assertIn("QUORUM_R = 0.9", js)
        self.assertRegex(js, r"var N = 60;")


if __name__ == "__main__":
    unittest.main()
