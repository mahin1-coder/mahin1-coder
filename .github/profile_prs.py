"""Refresh the public Microsoft PRs on this profile without rewriting other sections."""
import json
import re
import subprocess
from pathlib import Path

FEATURED = "https://github.com/microsoft/Olive/pull/2834"
LIMIT = 6
SUMMARIES = {
    "SkillOpt/610": "Bound review excerpts for repeated tasks while retaining every source session ID.",
    "essex-toolkit/454": "Keep valid embeddings usable when the provider omits token counts.",
    "ai-agent-evals/88": "Render evaluation reports even when the agent URL is missing.",
    "lost_in_conversation/11": "Preserve Python function headers and local imports during answer extraction.",
    "MegaDetector-Classifier/13": "Match crop labels by exact filename across Windows and Unix paths.",
}

QUERY = """
fragment Entry on PullRequest {
  url title createdAt state isDraft author { login } repository { visibility }
}
query {
  repository(owner: "microsoft", name: "Olive") {
    pullRequest(number: 2834) { ...Entry }
  }
  open: search(type: ISSUE, first: 7,
    query: "is:public is:pr org:microsoft author:mahin1-coder is:open sort:created-desc") {
    nodes { ...Entry }
  }
  merged: search(type: ISSUE, first: 7,
    query: "is:public is:pr org:microsoft author:mahin1-coder is:merged sort:created-desc") {
    nodes { ...Entry }
  }
}
"""


def fetch():
    output = subprocess.check_output(
        ["gh", "api", "graphql", "-f", "query=" + QUERY], timeout=60
    )
    response = json.loads(output)
    if response.get("errors"):
        raise ValueError("Incomplete GitHub response")
    return response["data"]


def status(pr):
    if pr["repository"]["visibility"] != "PUBLIC" or pr["author"]["login"] != "mahin1-coder":
        raise ValueError("Unexpected PR visibility or author")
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
        match = re.fullmatch(r"https://github\.com/microsoft/([\w.-]+)/pull/(\d+)", url)
        if not match:
            raise ValueError("Unexpected PR URL")
        label = status(pr)
        if url.lower() == FEATURED.lower() or label == "Closed":
            continue
        repo, number = match.groups()
        description = SUMMARIES.get(f"{repo}/{number}") or plain(pr["title"])
        row = f"| [{repo} #{number}]({url}) | {description} | {label} |"
        entries[url.lower()] = (pr["createdAt"], row)
    if not entries:
        raise ValueError("No recent PRs returned, keeping the existing profile")
    rows = sorted(entries.values(), reverse=True)[:LIMIT]
    return "\n".join([
        "| Microsoft project | Change | Status |",
        "| --- | --- | --- |",
        *(row for _, row in rows),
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
