"""Build a small historical comparison without vendoring the upstream source."""

import argparse
import difflib
import hashlib
import json
import shutil
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent


def fetch(repo, path, commit, checksum):
    url = f"https://raw.githubusercontent.com/{repo}/{commit}/{path}"
    with urllib.request.urlopen(url, timeout=30) as response:
        body = response.read()
    if hashlib.sha256(body).hexdigest() != checksum:
        raise ValueError(f"Digest mismatch at {commit}")
    return body.decode("utf8")


def haystack():
    repo, path = "deepset-ai/haystack", "haystack/components/rankers/meta_field.py"
    before = fetch(
        repo,
        path,
        "30ba18c590a18dcb4f004eaa72c2d6c9626c982c",
        "03d404e7cd0e962f6fb73dbb8f6966d5de4b04a8695ac8c608da8c4df649ead7",
    )
    after = fetch(
        repo,
        path,
        "63dcc3c4eee8db85dd50632ea6f28190a11e14e3",
        "be5423729969d445b8502ed02a144af6c0aa335cee10f430b050b1b445e9f581",
    )
    anchor = "        self.weight = weight"
    if before.count(anchor) != 1:
        raise ValueError("Constructor changed")
    partial = before.replace(
        anchor,
        '        if weight != weight:\n            raise ValueError("Invalid weight")\n' + anchor,
    )
    return before, after, partial, "constructor-only"


def fastmcp():
    repo, path = "PrefectHQ/fastmcp", "fastmcp_slim/fastmcp/tools/tool_transform.py"
    before = fetch(
        repo,
        path,
        "02c121cbeca260f130ba215d49e87b56be88e15f",
        "74dfc056e7b18327a722f27eed3dac5547610e2d59730bf80a4e77b1737347e5",
    )
    after = fetch(
        repo,
        path,
        "b25a1c5e905538d386f88729d70c598271207375",
        "6af6213ecc93fbcfc6f526817ad880b158446b9e9d4f9af0ba8072fa33456387",
    )
    anchor = 'arguments[param_name] = param_schema["default"]'
    if before.count(anchor) != 1:
        raise ValueError("Default lookup changed")
    return before, after, before.replace(anchor, anchor + ".copy()"), "shallow"


def prepare(profile, dest):
    before, after, partial, variant = {"haystack": haystack, "fastmcp": fastmcp}[profile]()
    here = HERE / profile
    case = json.loads((here / "case.json").read_bytes())
    filename = case["source"][0]
    dest.mkdir(parents=True, exist_ok=False)
    (dest / filename).write_bytes(before.encode())
    for name in ["case.json", *set(case["files"]) - {filename}]:
        shutil.copyfile(here / name, dest / name)
    with (dest / "pairs.jsonl").open("w", encoding="utf8") as stream:
        for name, new, label in [
            ("upstream", after, "correct"),
            (variant, partial, "incorrect"),
        ]:
            patch = "".join(
                difflib.unified_diff(
                    before.splitlines(True),
                    new.splitlines(True),
                    fromfile="a/" + filename,
                    tofile="b/" + filename,
                )
            )
            (dest / f"{name}.diff").write_bytes(patch.encode())
            print(
                json.dumps(dict(case="case.json", patch=f"{name}.diff", label=label)), file=stream
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=("fastmcp", "haystack"))
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    prepare(args.profile, args.directory)
