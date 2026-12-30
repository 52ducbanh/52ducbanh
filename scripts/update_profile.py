#!/usr/bin/env python3
"""Update GitHub profile metrics inside profile-neofetch-{dark,light}.svg.

Uses only Python stdlib so GitHub Actions runs in ~2 seconds with zero extra dependencies.
Set optional env GH_STATS_TOKEN (PAT with read:user) to include private contribution counts.
Falls back cleanly to GITHUB_TOKEN (public metrics only).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVG_FILES = [
    ROOT / "profile-neofetch-dark.svg",
    ROOT / "profile-neofetch-light.svg",
]

QUERY = """
query($login: String!) {
  user(login: $login) {
    repositories(privacy: PUBLIC, ownerAffiliations: OWNER) {
      totalCount
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
      }
      totalCommitContributions
      restrictedContributionsCount
    }
  }
}
""".strip()

# Layout constants matching build script (viewBox 880x328, monospace 11.4px)
RIGHT_X = 842.0
STATS_KEY_END_X = 374.0  # "Activity:" ends ~x=374
CHAR_ADVANCE = 6.30      # 11.4px Consolas/SF Mono average advance
FONT_PAD = 10.0


def fetch_stats(login: str, token: str) -> dict:
    payload = json.dumps({"query": QUERY, "variables": {"login": login}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "52ducbanh-profile-updater",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if "errors" in data:
        raise RuntimeError(f"GraphQL errors: {data['errors']}")
    user = data["data"]["user"]
    cc = user["contributionsCollection"]
    restricted = int(cc.get("restrictedContributionsCount") or 0)
    public_commits = int(cc.get("totalCommitContributions") or 0)
    total_contribs = int(cc["contributionCalendar"]["totalContributions"])
    public_repos = int(user["repositories"]["totalCount"])
    return {
        "public_repos": public_repos,
        "contribs_12m": total_contribs,
        "commits_12m": public_commits,
        "restricted_contribs": restricted,
    }


def format_stats_line(stats: dict) -> str:
    return (
        f"Repos: {stats['public_repos']:,} · "
        f"Contribs (12m): {stats['contribs_12m']:,} · "
        f"Commits: {stats['commits_12m']:,}"
    )


def update_svg_text(svg: str, stats_line: str, updated_date: str) -> str:
    text_width = len(stats_line) * CHAR_ADVANCE
    dot_end = max(STATS_KEY_END_X + 12.0, RIGHT_X - text_width - FONT_PAD)

    new_svg, n_val = re.subn(
        r'(<text\b[^>]*id="stats_value"[^>]*>)(.*?)(</text>)',
        rf"\g<1>{stats_line}\g<3>",
        svg,
        count=1,
        flags=re.DOTALL,
    )
    if n_val != 1:
        raise ValueError("Could not find id='stats_value' in SVG")

    new_svg, n_dots = re.subn(
        r'(<line\b[^>]*id="stats_dots"[^>]*\bx2=")[^"]+(")',
        rf"\g<1>{dot_end:.1f}\g<2>",
        new_svg,
        count=1,
    )
    if n_dots != 1:
        raise ValueError("Could not find id='stats_dots' in SVG")

    # Replace metadata comment cleanly
    if re.search(r"<!--\s*updated:.*?-->", new_svg):
        new_svg = re.sub(
            r"<!--\s*updated:.*?-->",
            f"<!-- updated: {updated_date} -->",
            new_svg,
            count=1,
        )
    else:
        new_svg = new_svg.replace("</svg>", f"  <!-- updated: {updated_date} -->\n</svg>", 1)

    return new_svg


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--login", default=os.environ.get("PROFILE_USERNAME", "52ducbanh"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    stats_token = (os.environ.get("GH_STATS_TOKEN") or "").strip()
    token = stats_token or (os.environ.get("GITHUB_TOKEN") or "").strip()
    if not token:
        print("Error: set GH_STATS_TOKEN or GITHUB_TOKEN.", file=sys.stderr)
        return 1

    mode = "public+private (GH_STATS_TOKEN)" if stats_token else "public-only (GITHUB_TOKEN)"
    stats = fetch_stats(args.login, token)
    line = format_stats_line(stats)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    print(f"Mode: {mode}")
    print(f"Raw:  {stats}")
    print(f"Line: {line}")

    if args.dry_run:
        return 0

    changed = False
    for path in SVG_FILES:
        old = path.read_text(encoding="utf-8")
        new = update_svg_text(old, line, today)
        if new != old:
            path.write_text(new, encoding="utf-8")
            print(f"Updated {path.name}")
            changed = True
        else:
            print(f"No change: {path.name}")

    return 0 if changed or True else 0


if __name__ == "__main__":
    raise SystemExit(main())
