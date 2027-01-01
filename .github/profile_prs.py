"""Refresh the public external PRs on this profile without rewriting other sections."""
import json
import re
import subprocess
from pathlib import Path

FEATURED = "https://github.com/microsoft/Olive/pull/2834"
SUMMARIES = {
    "microsoft/SkillOpt/610": "Bound review excerpts for repeated tasks while retaining every source session ID.",
    "microsoft/essex-toolkit/454": "Keep valid embeddings usable when the provider omits token counts.",
    "microsoft/ai-agent-evals/88": "Render evaluation reports even when the agent URL is missing.",
    "microsoft/lost_in_conversation/11": "Preserve Python function headers and local imports during answer extraction.",
    "microsoft/MegaDetector-Classifier/13": "Match crop labels by exact filename across Windows and Unix paths.",
    "microsoft/SkillOpt/628": "Use a single deadline for OfficeQA search requests.",
    "microsoft/SkillOpt/629": "Resume document question answering after a damaged result row.",
    "microsoft/SkillOpt/630": "Reject duplicate answer labels before shuffling LiveMath choices.",
    "microsoft/onnxruntime/34968": "Include the upper histogram bin in asymmetric percentile calibration.",
    "NVlabs/FoundationPose/419": "Scale camera intrinsics per frame without modifying the cached calibration.",
    "NVlabs/RADIO/194": "Load partial DINOv2 LayerScale checkpoints.",
    "teslamotors/informed/508": "Allow variable-length arrays as initial values in TypeScript.",
    "bytedance/Sa2VA/174": "Handle mixed data types and combine SAMTok training losses.",
}

SEARCH = "is:public is:pr author:mahin1-coder -user:mahin1-coder sort:created-desc"
QUERY = """
fragment Entry on PullRequest {
  url title createdAt state isDraft author { login } repository { visibility nameWithOwner }
}
query($filter: String!, $after: String) {
  repository(owner: "microsoft", name: "Olive") {
    pullRequest(number: 2834) { ...Entry }
  }
  search(type: ISSUE, first: 100, after: $after, query: $filter) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes { ...Entry }
  }
}
"""


def fetch():
    data = {}
    for state in ("open", "merged"):
        nodes = []
        cursors = set()
        args = ["gh", "api", "graphql", "-f", "query=" + QUERY,
                "-f", f"filter={SEARCH} is:{state}"]
        after = []
        while True:
            response = json.loads(subprocess.check_output(args + after, timeout=60))
            if response.get("errors"):
                raise ValueError("Incomplete GitHub response")
            result = response["data"]
            data["repository"] = result["repository"]
            page = result["search"]
            nodes.extend(page["nodes"])
            if not page["pageInfo"]["hasNextPage"]:
                if len(nodes) != page["issueCount"]:
                    raise ValueError("Incomplete GitHub search")
                break
            cursor = page["pageInfo"]["endCursor"]
            if not cursor or cursor in cursors:
                raise ValueError("Invalid GitHub cursor")
            cursors.add(cursor)
            after = ["-f", "after=" + cursor]
        data[state] = {"nodes": nodes}
    return data


def status(pr):
    repo = pr["repository"]
    if repo["visibility"] != "PUBLIC" or (pr["author"] or {}).get("login") != "mahin1-coder":
        raise ValueError("Unexpected PR visibility or author")
    if not pr["url"].lower().startswith(f"https://github.com/{repo['nameWithOwner']}/pull/".lower()):
        raise ValueError("PR URL does not match repository")
    if pr["state"] == "OPEN":
        return "Draft" if pr["isDraft"] else "Open"
    return {"MERGED": "Merged", "CLOSED": "Closed"}[pr["state"]]


def plain(text):
    # Titles are data, never Markdown, HTML or additional table cells.
    return re.sub(r"([^\w\s])", lambda m: f"&#{ord(m[0])};", " ".join(text.split()))


def recent(data):
    entries = {}
    for pr in data["open"]["nodes"] + data["merged"]["nodes"]:
        url = pr["url"]
        match = re.fullmatch(r"https://github\.com/([a-zA-Z0-9-]+)/([\w.-]+)/pull/(\d+)", url)
        if not match:
            raise ValueError("Unexpected PR URL")
        label = status(pr)
        owner, repo, number = match.groups()
        if owner.lower() == "mahin1-coder" or url.lower() == FEATURED.lower() or label == "Closed":
            continue
        description = SUMMARIES.get(f"{owner}/{repo}/{number}") or plain(pr["title"])
        row = f"| [{owner}/{repo} #{number}]({url}) | {description} | {label} |"
        entries[url.lower()] = (label == "Merged", pr["createdAt"], row)
    if not entries:
        raise ValueError("No recent PRs returned, keeping the existing profile")
    rows = sorted(entries.values(), reverse=True)
    return "\n".join([
        "| Project | Change | Status |",
        "| --- | --- | --- |",
        *(row for _, _, row in rows),
    ])


def update(text, data):
    olive = data["repository"]["pullRequest"]
    if olive["url"].lower() != FEATURED.lower():
        raise ValueError("Unexpected featured PR")
    markers = [
        "## Open source\n", "<!-- olive-status -->", "<!-- /olive-status -->",
        "<!-- microsoft-prs -->", "<!-- /microsoft-prs -->", "## Experience\n",
    ]
    if any(text.count(m) != 1 for m in markers):
        raise ValueError("Missing or duplicate section markers")
    positions = [text.index(m) for m in markers]
    if positions != sorted(positions):
        raise ValueError("Unexpected marker order")
    _, start, end, left, right, _ = positions
    if "\n" in text[start:end] or "\n## " in text[left:right]:
        raise ValueError("Section boundaries changed")
    return (text[:start + len(markers[1])] + status(olive)
            + text[end:left + len(markers[3])] + "\n\n" + recent(data)
            + "\n\n" + text[right:])


if __name__ == "__main__":
    path = Path("README.md")
    original = path.read_bytes()
    result = update(original.decode(), fetch()).encode()
    if result != original:
        path.write_bytes(result)
