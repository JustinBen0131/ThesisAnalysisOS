"""The picture of how the parts connect names only what is in the tree, and cannot drift from its script."""

from __future__ import annotations

import html
import importlib.util
import re
import unittest

from helpers import REPO


def load():
    spec = importlib.util.spec_from_file_location("system_map", REPO / "docs" / "system.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def said_by(picture):
    """Everything the picture says, in order, with the markup and the style sheet taken out."""
    body = re.sub(r"<style>.*?</style>", "", picture, flags=re.S)
    return [line for line in html.unescape(re.sub(r"<[^>]+>", "\n", body)).split("\n") if line.strip()]


class TestSystemMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.system = load()
        cls.saved = {theme: path.read_text(encoding="utf-8") for theme, path in cls.system.PICTURES.items()}
        cls.stills = {theme: path.read_text(encoding="utf-8") for theme, path in cls.system.STILLS.items()}

    def test_the_saved_pictures_are_what_the_script_draws_now(self):
        for theme in self.saved:
            self.assertEqual(self.saved[theme], self.system.draw(theme), theme)
            self.assertEqual(self.stills[theme], self.system.draw(theme, still=True), theme)

    def test_every_part_the_picture_names_is_in_the_tree(self):
        named = self.system.parts()
        self.assertGreater(len(named), 8)
        for part in named:
            self.assertTrue((REPO / part).exists(), part)
            for picture in list(self.saved.values()) + list(self.stills.values()):
                self.assertIn(part, said_by(picture))                            # drawn as its own part, spelled as its path

    def test_the_claim_check_speaks_with_the_engines_own_verdicts(self):
        # The headline says the repository holds its claims to the rule it gives a result. This is where that is so.
        claims = (REPO / "evals" / "claims.py").read_text(encoding="utf-8")
        self.assertIn("from taos_core import basis", claims)
        self.assertIn("basis.verdict(", claims)
        from taos_core import basis
        self.assertEqual(sorted(word for word, _ in self.system.ANSWERS), sorted(basis.STATES))

    def test_both_themes_and_their_stills_say_the_same_thing(self):
        self.assertEqual(said_by(self.saved["dark"]), said_by(self.saved["light"]))
        self.assertEqual(said_by(self.stills["dark"]), said_by(self.stills["light"]))
        self.assertEqual(said_by(self.stills["dark"]), said_by(self.saved["dark"]))   # the dot that moves says nothing

    def test_each_picture_is_legible_small_and_loads_nothing(self):
        for theme in self.saved:
            for picture in (self.saved[theme], self.stills[theme]):
                self.assertEqual(self.system.story.problems(theme, picture), [], theme)

    def test_a_still_has_nothing_that_moves_and_the_picture_stops_when_asked(self):
        for theme, still in self.stills.items():
            self.assertNotIn("animation", still, theme)
            self.assertNotIn("@keyframes", still, theme)
            self.assertIn("@media (prefers-reduced-motion:reduce){*{animation:none!important}}", self.saved[theme], theme)

    def test_the_picture_reads_the_same_to_a_reader_who_cannot_see_it(self):
        told = self.system.told()
        for word in [part for part in self.system.parts()] + [word for word, _ in self.system.ANSWERS]:
            self.assertIn(word, told)
        for picture in self.saved.values():
            self.assertIn(html.escape(told), picture)

    def test_the_front_page_offers_the_still_first_to_a_reader_who_asks_for_less_motion(self):
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        order = ['media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/system-dark-still.svg"',
                 'media="(prefers-reduced-motion: reduce)" srcset="docs/system-light-still.svg"',
                 'media="(prefers-color-scheme: dark)" srcset="docs/system-dark.svg"',
                 'src="docs/system-light.svg"']
        places = [readme.find(source) for source in order]
        self.assertNotIn(-1, places)
        self.assertEqual(places, sorted(places))                                 # a browser takes the first that fits
        self.assertIn("docs/system.py", readme)


if __name__ == "__main__":
    unittest.main()
