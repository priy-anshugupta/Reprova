"""Explicit network step. Fetch pinned public Git objects into bare repositories."""

import json
import subprocess

from replay import LOCK, REPOS, ROOT


def main():
    entries = json.loads(LOCK.read_bytes())
    ROOT.mkdir(parents=True, exist_ok=True)
    for repo in REPOS.values():
        folder = ROOT / repo.replace("/", "-")
        refs = sorted({m["fix"] for m in entries.values() if m["repo"] == repo})
        if not folder.exists():
            subprocess.run(["git", "init", "--bare", str(folder)], check=True)

        def git(*args, check=True, folder=folder):
            return subprocess.run(
                ["git", "-C", str(folder), *args],
                check=check,
                timeout=300,
                stderr=None if check else subprocess.DEVNULL,
            )

        if any(git("cat-file", "-e", sha + "^1", check=False).returncode for sha in refs):
            git("fetch", "--no-tags", "--depth=2", f"https://github.com/{repo}.git", *refs)
        for sha in refs:
            git("cat-file", "-e", sha + "^1")
        print(repo, len(refs), "verified commit pairs")


if __name__ == "__main__":
    main()
