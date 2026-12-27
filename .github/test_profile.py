import unittest
from unittest.mock import patch

from profile_prs import FEATURED, fetch, recent, update


PROFILE = """Intro with a line break  \n
## Open source
Olive · <!-- olive-status -->Open<!-- /olive-status -->
Keep my notes.
<!-- microsoft-prs -->

Old table

<!-- /microsoft-prs -->
## Experience
Unrelated text  \n"""


def entry(n, state="OPEN", **kwargs):
    return dict(url=f"https://github.com/microsoft/Example/pull/{n}",
                author={"login": "mahin1-coder"}, repository={"visibility": "PUBLIC"},
                title="Example", state=state, createdAt=f"2026-01-{n:02}T00:00:00Z",
                isDraft=False) | kwargs


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.olive = entry(9, url=FEATURED)
        self.data = {
            "repository": {"pullRequest": self.olive},
            "open": {"nodes": [entry(1), self.olive, entry(2, isDraft=True)]},
            "merged": {"nodes": [entry(3, "MERGED")]},
        }

    def test_stable_update_preserves_manual_text(self):
        new = update(PROFILE, self.data)
        self.assertEqual(new, PROFILE.replace("Old table", recent(self.data)))
        self.assertEqual(new, update(new, self.data))
        self.assertNotIn(FEATURED, new)
        self.assertIn("| Draft |", new)
        self.assertIn("| Merged |", new)
        self.assertIn("| Open |", new)

    def test_status_changes_and_closed_entries(self):
        self.olive["state"] = "MERGED"
        self.data["open"]["nodes"][0]["state"] = "CLOSED"
        new = update(PROFILE, self.data)
        self.assertIn("<!-- olive-status -->Merged", new)
        self.assertNotIn("Example #1]", new)
        self.olive["state"] = "CLOSED"
        self.assertIn("<!-- olive-status -->Closed", update(new, self.data))

    def test_six_most_recent_distinct_entries(self):
        self.data["open"]["nodes"].extend(entry(n) for n in (7, 4, 2, 5, 6, 5))
        rows = recent(self.data).splitlines()[2:]
        self.assertEqual(len(rows), 6)
        for row, n in zip(rows, range(7, 1, -1)):
            self.assertIn(f"Example #{n}]", row)

    def test_featured_url_is_case_insensitive(self):
        self.data["open"]["nodes"].append(entry(8, url=FEATURED.lower()))
        self.assertEqual(len(recent(self.data).splitlines()), 5)

    def test_plain_title(self):
        self.data["open"]["nodes"][0]["title"] = "Fix | [link](url)\n<img>"
        table = recent(self.data)
        self.assertNotIn("<img>", table)
        self.assertNotIn("[link]", table)
        self.assertEqual(table.splitlines()[-1].count("|"), 4)

    def test_invalid_markers(self):
        for invalid in (PROFILE.replace("<!-- microsoft-prs -->", ""), PROFILE * 2,
                        PROFILE.replace("Old table", "## Other heading\n"),
                        PROFILE.replace("<!-- /microsoft-prs -->", "") + "<!-- /microsoft-prs -->"):
            with self.assertRaises(ValueError):
                update(invalid, self.data)

    def test_wrong_source_or_empty_search(self):
        for invalid in (entry(1, author={"login": "other"}),
                        entry(1, repository={"visibility": "PRIVATE"}),
                        entry(1, url="https://github.com/other/project/pull/1"), self.olive):
            with self.assertRaises(ValueError):
                recent({"open": {"nodes": [invalid]}, "merged": {"nodes": []}})

    @patch("profile_prs.subprocess.check_output", return_value=b'{"errors": [{}]}')
    def test_incomplete_response(self, _):
        with self.assertRaises(ValueError):
            fetch()


if __name__ == "__main__":
    unittest.main()
