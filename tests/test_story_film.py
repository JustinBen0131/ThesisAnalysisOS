"""The film at the top of README.md is drawn from a saved run of its story, and cannot drift from it."""

from __future__ import annotations

import html
import importlib.util
import json
import re
import unittest

from helpers import REPO


def load():
    spec = importlib.util.spec_from_file_location("story_film", REPO / "docs" / "story.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def said_by(picture, between="\n"):
    """Everything the picture says, in order, with the markup and the style sheet taken out."""
    body = re.sub(r"<style>.*?</style>", "", picture, flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", between, body))


class TestFilm(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.story = load()
        cls.said = cls.story.heard()
        cls.saved = {theme: path.read_text(encoding="utf-8") for theme, path in cls.story.PICTURES.items()}

    def test_the_saved_pictures_are_what_the_script_draws_now(self):
        for theme, picture in self.saved.items():
            self.assertEqual(picture, self.story.draw(theme, self.said), theme)

    def test_the_terminal_shows_what_the_engine_printed_in_the_saved_run(self):
        record = json.loads(self.story.RECORD.read_text(encoding="utf-8"))
        answer = next(step for step in record["steps"] if step["id"] == "after")
        self.assertEqual(len(answer["printed"]), 3)                              # the film shows the whole answer
        for theme, picture in self.saved.items():
            flat = said_by(picture, between="")
            for line in [answer["command"]] + answer["printed"]:
                self.assertIn(line, flat, theme)
            self.assertIn("saved run: " + self.story.RECORD.relative_to(REPO).as_posix(), flat, theme)

    def test_the_film_is_refused_when_the_saved_run_stops_answering_stale(self):
        record = json.loads(self.story.RECORD.read_text(encoding="utf-8"))
        answer = next(step for step in record["steps"] if step["id"] == "after")
        answer["printed"][0] = answer["printed"][0].replace("stale", "holds", 1)
        with self.assertRaises(ValueError):
            self.story.heard(record)

    def test_both_themes_say_the_same_thing(self):
        self.assertEqual(said_by(self.saved["dark"]), said_by(self.saved["light"]))

    def test_each_picture_is_legible_small_and_loads_nothing(self):
        for theme, picture in self.saved.items():
            self.assertEqual(self.story.problems(theme, picture), [], theme)
            self.assertLess(len(picture.encode("utf-8")), self.story.LIMIT, theme)

    def test_a_faint_colour_or_an_outside_address_is_refused(self):
        kept = dict(self.story.THEMES["dark"])
        try:
            self.story.THEMES["dark"]["mute"] = "#3a3f47"                        # too faint to read on the card
            with self.assertRaises(ValueError):
                self.story.draw("dark", self.said)
        finally:
            self.story.THEMES["dark"].update(kept)
        outside = self.saved["dark"].replace("</svg>", '<image href="https://example.org/x.png"/></svg>')
        self.assertTrue(self.story.problems("dark", outside))

    def test_without_motion_the_picture_is_its_last_frame(self):
        for theme, picture in self.saved.items():
            self.assertIn("@media (prefers-reduced-motion:reduce){*{animation:none!important}}", picture, theme)
            last = re.search(r'<text[^>]*class="([^"]*)"[^>]*>Something changed\.', picture)
            first = re.search(r'<text[^>]*class="([^"]*)"[^>]*>Every piece of work says finished\.', picture)
            self.assertIn("p", last.group(1).split(), theme)                     # still shown when nothing moves
            self.assertNotIn("p", first.group(1).split(), theme)

    def test_a_still_is_the_last_frame_with_nothing_that_moves(self):
        for theme, path in self.story.STILLS.items():
            still = path.read_text(encoding="utf-8")
            self.assertEqual(still, self.story.draw(theme, self.said, still=True), theme)
            self.assertNotIn("animation", still, theme)
            self.assertNotIn("@keyframes", still, theme)
            self.assertEqual(self.story.problems(theme, still), [], theme)
            flat = said_by(still, between="")
            for line in ["Something changed.", self.said["command"]] + self.said["lines"]:
                self.assertIn(line, flat, theme)
            self.assertNotIn("Every piece of work says finished.", flat, theme)   # the first act is not in it

    def test_the_front_page_offers_the_still_first_to_a_reader_who_asks_for_less_motion(self):
        readme = (REPO / "README.md").read_text(encoding="utf-8")
        order = ['media="(prefers-reduced-motion: reduce) and (prefers-color-scheme: dark)" srcset="docs/story-dark-still.svg"',
                 'media="(prefers-reduced-motion: reduce)" srcset="docs/story-light-still.svg"',
                 'media="(prefers-color-scheme: dark)" srcset="docs/story-dark.svg"',
                 'src="docs/story-light.svg"']
        places = [readme.find(source) for source in order]
        self.assertNotIn(-1, places)
        self.assertEqual(places, sorted(places))                                 # a browser takes the first that fits
        self.assertIn(self.story.RECORD.relative_to(REPO).as_posix(), readme)


if __name__ == "__main__":
    unittest.main()
