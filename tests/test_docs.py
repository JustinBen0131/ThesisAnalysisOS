"""Every page leads to the page that follows it, and what a page cites is there."""

from __future__ import annotations

import copy
import importlib.util
import re
import unittest

from helpers import REPO


def load():
    spec = importlib.util.spec_from_file_location("docs_trail", REPO / "docs" / "trail.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestTrail(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trail = load()
        cls.said = cls.trail.chart()
        cls.verbs = cls.trail.the_command_line()

    def cited(self, text):
        return self.trail.cited("docs/README.md", text=text, parser=self.verbs)

    def shape(self, text):
        return self.trail.shape("docs/README.md", text=text)

    def test_every_page_has_a_place_or_is_named_as_left_out(self):
        self.assertEqual(self.trail.unplaced(self.said), [])
        self.assertEqual(self.trail.missing_sections(self.said), [])

    def test_every_page_closes_with_the_lines_the_script_writes_now(self):
        self.assertEqual(self.trail.stale(self.said), [], "run: python3 docs/trail.py --write")

    def test_following_next_from_the_front_page_reaches_every_page_once_and_ends_at_the_map(self):
        order = [page for page, _ in self.trail.stops(self.said)]
        page, walked = order[0], []
        while page != self.said["map"]:
            walked.append(page)
            self.assertLessEqual(len(walked), len(order), "the trail runs in a circle")
            onward = re.search(r"\*\*Next\*\* · \[.*\]\(([^)]+)\)", self.trail.read(page)).group(1)
            page = self.trail.lands(page, onward)[0].relative_to(REPO).as_posix()
        self.assertEqual(walked + [page], order)

    def test_what_every_page_cites_is_there(self):
        wrong = []
        for page in self.trail.every_page():
            if page not in self.said["links_point_elsewhere"]:
                wrong += self.trail.cited(page, parser=self.verbs)
        self.assertEqual(wrong, [])

    def test_every_page_on_the_trail_is_made_the_same_way(self):
        wrong = []
        for page, _ in self.trail.stops(self.said):
            wrong += self.trail.shape(page)
        self.assertEqual(wrong, [])

    def test_a_missing_file_a_missing_heading_and_an_unknown_verb_are_each_caught(self):
        self.assertEqual(self.cited("# A\n\n[there](METHOD.md), [here](#a)\n\n```sh\n./taos status\n```\n"), [])
        self.assertEqual(len(self.cited("# A\n\n[gone](NOT_A_PAGE.md)\n")), 1)
        self.assertEqual(len(self.cited("# A\n\n[lost](METHOD.md#no-such-heading)\n")), 1)
        self.assertEqual(len(self.cited("# A\n\n[lost](#no-such-heading)\n")), 1)
        self.assertEqual(len(self.cited("# A\n\n[out](../../elsewhere.md)\n")), 1)
        self.assertEqual(len(self.cited('# A\n\n<img src="no-such-picture.svg" alt="a picture">\n')), 1)
        self.assertEqual(len(self.cited("# A\n\n```sh\n./taos no-such-verb\n```\n")), 1)
        self.assertEqual(len(self.cited("# A\n\nRun `python3 evals/no_such_file.py` here.\n")), 1)
        self.assertEqual(len(self.cited("Run `python3 -B examples/check_span/absent.py`.")), 1)
        self.assertEqual(len(self.cited("Run `python3 -B -I taos no-such-verb`.")), 1)

    def test_a_command_for_the_readers_own_files_is_left_alone(self):
        self.assertEqual(self.cited("# A\n\nRun `python3 analysis/check.py` in your own folder.\n"), [])
        self.assertEqual(self.cited("Run `python3 -B /path/to/taos status`."), [])
        self.assertEqual(self.cited("# A\n\n```sh\n./taos use ~/my-analysis --check \"python3 analysis/check.py\"\n```\n"), [])
        self.assertEqual(self.cited("# A\n\n[elsewhere](https://example.org/no-such-page)\n"), [])

    def test_a_badly_made_page_is_caught(self):
        self.assertEqual(self.shape("# A\n\n## B\n\n```sh\nls\n```\n"), [])
        for text in ("## B\n",                                                   # no first-level heading
                     "# A\n\n### C\n",                                           # a level is skipped
                     "# A\n\n```\nls\n```\n",                                    # a code block with no language
                     "# A\n\n```bash\nls\n```\n",                                # another name for sh
                     '# A\n\n<img src="story-dark.svg">\n',                      # a picture with no description
                     "# A \n",                                                   # a line that ends in a space
                     "# A\n\n\n\nB\n"):                                          # two blank lines in a row
            self.assertEqual(len(self.shape(text)), 1, repr(text))

    def test_code_is_never_read_as_prose(self):
        text = "# A\n\n```text\n## not a heading\n[not a link](NOT_A_PAGE.md)\n\n\n\nstill code   \n```\n"
        self.assertEqual(self.shape(text), [])
        self.assertEqual(self.cited(text), [])

    def test_a_page_with_no_place_and_a_place_with_no_page_are_caught(self):
        said = copy.deepcopy(self.said)
        said["sections"][0]["pages"].remove("MANUAL.md")
        self.assertTrue(any(line.startswith("MANUAL.md is not on the trail") for line in self.trail.unplaced(said)))
        said = copy.deepcopy(self.said)
        said["sections"][0]["pages"].append("docs/NOT_A_PAGE.md")
        self.assertTrue(any("is not a file" in line for line in self.trail.unplaced(said)))
        said = copy.deepcopy(self.said)
        said["sections"][0]["name"] = "A section the map does not have"
        self.assertEqual(len(self.trail.missing_sections(said)), 1)

    def test_writing_the_closing_lines_twice_changes_nothing(self):
        for page, _ in self.trail.stops(self.said):
            once = self.trail.closed(page, self.said)
            self.assertEqual(self.trail.closed(page, self.said, text=once), once, page)
            self.assertEqual(self.trail.body(once), self.trail.body(self.trail.body(once)), page)


if __name__ == "__main__":
    unittest.main()
