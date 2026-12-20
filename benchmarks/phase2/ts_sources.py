"""Select the dependency closure of a date-fns operation on both trees."""

import posixpath
import re


def select(files, paths, setup, git, fix):
    entry = "src/" + setup.split("./src/")[1].split("/")[0] + "/index.ts"
    if entry not in paths:
        raise ValueError("Target absent from diff")
    candidate = git("show", fix + ":" + entry)
    todo = [entry]
    selected = {}
    while todo:
        path = todo.pop()
        if path in selected:
            continue
        if path == "src/_lib/getRoundingMethod/index.ts" and path not in files:
            # The PR renamed this helper without modifying it. Make both paths
            # immutable on both sides, leaving only the operation patchable.
            alias = files["src/_lib/roundingMethods/index.ts"]
            if alias != git("show", fix + ":" + path):
                raise ValueError("Renamed helper changed")
            files[path] = alias
        selected[path] = files[path]
        raw = files[path] + (b"\n" + candidate if path == entry else b"")
        for target in re.findall(
            rb'(?m)^(?:import |export |\} from )[^\n]*?["\'](\.[^"\']+)\.js["\']', raw
        ):
            todo.append(
                posixpath.normpath(posixpath.join(posixpath.dirname(path), target.decode() + ".ts"))
            )
    return selected, [entry]
