import json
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
    return {
        "url": f"https://github.com/microsoft/Example/pull/{n}",
        "author": {"login": "mahin1-coder"},
        "repository": {"visibility": "PUBLIC", "nameWithOwner": "microsoft/Example"},
        "title": "Example", "state": state, "createdAt": f"2026-01-{n:02}T00:00:00Z",
        "isDraft": False,
    } | kwargs


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.olive = entry(9, url=FEATURED, repository={"visibility": "PUBLIC", "nameWithOwner": "microsoft/Olive"})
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

    def test_all_external_projects_and_older_merges_survive(self):
        self.data["open"]["nodes"].extend(entry(n) for n in (7, 4, 2, 5, 6, 5))
        for owner in ("NVlabs", "teslamotors", "apple", "ByteDance-Seed", "bytedance"):
            self.data["open"]["nodes"].append(entry(
                8, url=f"https://github.com/{owner}/Example/pull/8", isDraft=True,
                repository={"visibility": "PUBLIC", "nameWithOwner": f"{owner}/Example"}))
        rows = recent(self.data).splitlines()[2:]
        self.assertEqual(len(rows), 12)
        self.assertEqual(sum("Example #2]" in row for row in rows), 1)
        self.assertIn("Merged", next(row for row in rows if "Example #3]" in row))
        self.assertIn("Merged", rows[0])
        self.assertTrue(all("Draft" in row for row in rows[1:6]))
        self.assertIn("microsoft/Example #1]", rows[-1])

    def test_other_organizations_cannot_inherit_microsoft_summaries(self):
        self.data["open"]["nodes"].append(entry(
            8, url="https://github.com/NVlabs/SkillOpt/pull/610", title="Distinct change",
            repository={"visibility": "PUBLIC", "nameWithOwner": "NVlabs/SkillOpt"}))
        self.assertIn("Distinct change", recent(self.data))

    def test_reject_bad_repo_or_non_public_record(self):
        for url, name in [
            ("https://github.com/microsoft/Example/pull/77", "microsoft/Unrelated"),
            ("https://github.com/microsoft/Example/pull/77#fragment", "microsoft/Example"),
            ("https://example.org/microsoft/Example/pull/77", "microsoft/Example"),
        ]:
            bad = entry(7, url=url, repository={"visibility": "PUBLIC", "nameWithOwner": name})
            with self.assertRaises(ValueError, msg=url):
                recent({"open": {"nodes": [bad]}, "merged": {"nodes": []}})

    def test_own_repositories_are_excluded(self):
        before = recent(self.data)
        self.data["merged"]["nodes"].append(entry(
            8, "MERGED", url="https://github.com/Mahin1-Coder/App/pull/1",
            repository={"visibility": "PUBLIC", "nameWithOwner": "Mahin1-Coder/App"}))
        self.assertEqual(before, recent(self.data))

    def test_featured_url_is_case_insensitive(self):
        self.data["open"]["nodes"].append(dict(self.olive, url=FEATURED.lower()))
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
        for invalid in (entry(1, author=None), entry(1, author={"login": "other"}),
                        entry(1, repository={"visibility": "PRIVATE"}),
                        entry(1, url="https://github.com/other/project/pull/1"), self.olive):
            with self.assertRaises(ValueError):
                recent({"open": {"nodes": [invalid]}, "merged": {"nodes": []}})

    def page(self, nodes, count, cursor=None):
        return json.dumps({"data": {
            "repository": self.data["repository"],
            "search": {"nodes": nodes, "issueCount": count,
                       "pageInfo": {"hasNextPage": bool(cursor), "endCursor": cursor}},
        }}).encode()

    @patch("profile_prs.subprocess.check_output")
    def test_all_pages_and_independent_searches(self, request):
        request.side_effect = [
            self.page([entry(1)], 2, "next"),
            self.page([entry(2)], 2),
            self.page([entry(3, "MERGED")], 1),
        ]
        data = fetch()
        self.assertEqual(data["open"]["nodes"], [entry(1), entry(2)])
        self.assertEqual(data["merged"]["nodes"], [entry(3, "MERGED")])
        calls = [call.args[0] for call in request.call_args_list]
        self.assertIn("after=next", calls[1])
        self.assertNotIn("after=next", calls[2])
        self.assertIn("is:merged", calls[2][-1])
        self.assertNotIn("org:microsoft", calls[0][-1])

    @patch("profile_prs.subprocess.check_output")
    def test_truncated_and_repeated_pages_are_rejected(self, request):
        page = self.page([entry(1)], 3, "same")
        request.side_effect = [self.page([entry(1)], 3), page, page]
        with self.assertRaises(ValueError):
            fetch()
        with self.assertRaises(ValueError):
            fetch()

    @patch("profile_prs.subprocess.check_output", return_value=b'{"errors": [{}]}')
    def test_incomplete_response(self, _):
        with self.assertRaises(ValueError):
            fetch()


if __name__ == "__main__":
    unittest.main()
