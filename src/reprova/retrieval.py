"""Validate provider coordinates and assemble excerpts from the approved bytes only."""

import ast
import re
from dataclasses import dataclass
from itertools import zip_longest
from pathlib import PurePosixPath

from .adapters import ADAPTERS
from .domain import Blocked, canonical, digest
from .trees import hashes

MAX_CHARS = 9000
MAX_FOLLOWUPS = 2


class StaleIndex(Blocked):
    """A fresh temporary index may resolve this error."""


@dataclass(frozen=True)
class Span:
    path: str
    start: int
    end: int
    provider: str
    role: str | None = None
    symbol: str | None = None


def _range(pair, limit):
    if (
        not isinstance(pair, list)
        or len(pair) != 2
        or any(type(n) is not int for n in pair)
        or not 1 <= pair[0] <= pair[1] <= limit
    ):
        raise Blocked("Invalid CodeAtlas source range")
    return pair


def parse_packet(files, packet):
    """Validate the complete packet before selecting even one excerpt."""
    if not isinstance(packet, dict) or packet.get("error"):
        raise Blocked("Invalid CodeAtlas response")
    stale = packet.get("stale_sources")
    if type(stale) is not int or stale < 0:
        raise Blocked("Invalid CodeAtlas freshness data")
    if stale:
        raise StaleIndex("Stale CodeAtlas source")
    blocks = packet.get("blocks")
    next_reads = packet.get("read_next", [])
    budget = packet.get("budget", {})
    if (
        not isinstance(blocks, list)
        or not isinstance(next_reads, list)
        or not isinstance(budget, dict)
    ):
        raise Blocked("Invalid CodeAtlas block inventory")
    sufficient = packet.get("sufficient")
    estimate = budget.get("used_est")
    if (sufficient is not None and type(sufficient) is not bool) or (
        estimate is not None and (type(estimate) is not int or estimate < 0)
    ):
        raise Blocked("Invalid CodeAtlas coverage data")

    def label(item, key):
        value = item.get(key)
        if value is not None and (not isinstance(value, str) or len(value) > 512):
            raise Blocked("Invalid CodeAtlas label")
        return value

    counts = {}

    def location(item):
        if not isinstance(item, dict):
            raise Blocked("Invalid CodeAtlas block")
        name = item.get("file")
        if not isinstance(name, str) or name not in files:
            raise Blocked("Unknown CodeAtlas source")
        if name not in counts:
            counts[name] = len(files[name].decode().splitlines())
        return name, *_range(item.get("lines"), counts[name])

    spans = []
    unresolved = []
    for block in blocks:
        name, start, end = location(block)
        ranges = block.get("source_ranges", [[start, end]])
        if not isinstance(ranges, list) or not ranges:
            raise Blocked("Invalid CodeAtlas subranges")
        role, symbol = label(block, "role"), label(block, "symbol")
        source = block.get("source")
        if source is not None and not isinstance(source, str):
            raise Blocked("Invalid CodeAtlas source field")
        previous = start - 1
        for pair in ranges:
            lo, hi = _range(pair, end)
            if lo <= previous:
                raise Blocked("Overlapping or unordered CodeAtlas ranges")
            if lo > previous + 1:
                unresolved.append("range_gap")
            previous = hi
            if source:
                spans.append(Span(name, lo, hi, "atlas", role, symbol))
        if previous < end or block.get("truncated"):
            unresolved.append("truncated")
        if not source:
            unresolved.append("source_free")
    if sufficient is False:
        unresolved.append("insufficient")
    # Resolve explicit pointers locally. Never execute commands or accept provider text.
    followups = []
    for item in next_reads:
        name, lo, hi = location(item)
        if any(s.path == name and s.start <= lo and s.end >= hi for s in spans + followups):
            continue
        if len(followups) >= MAX_FOLLOWUPS:
            unresolved.append("followup_limit")
            continue
        if hi - lo >= 60:
            unresolved.append("followup_clipped")
        followups.append(Span(name, lo, min(hi, lo + 59), "atlas", "read_next"))
    if followups:
        spans[1:1] = followups
    return spans, dict(
        packet_digest=digest(canonical(packet)),
        confidence=label(packet, "confidence"),
        intent=label(packet, "intent"),
        sufficient=sufficient,
        estimated_tokens=estimate,
        unresolved=sorted(set(unresolved)),
        followups=len(followups),
    )


def local_evidence(files, issue, initial, slots):
    """Look for a named function's operation and a test calling it. Never import a module."""
    if slots <= 0:
        return []
    names = set(re.findall(r"\b[A-Za-z_]\w*\b", issue))
    paths = list(dict.fromkeys(span.path for span in initial))
    tests = sorted(
        p
        for p in files
        if any(p.endswith(a.extensions) and a.is_test(p) for a in ADAPTERS.values())
    )
    linked = [p for p in paths if p in tests]
    candidates = [p for p in paths if p not in tests][:3] + list(dict.fromkeys(linked + tests))[:3]
    best = {}
    for path in candidates:
        if not path.endswith(".py"):
            from .syntax import GRAMMARS, evidence

            if PurePosixPath(path).suffix not in GRAMMARS:
                continue
            test = path in tests
            role = "test_call" if test else "operation"
            for symbol, line in evidence(path, files[path], names, test):
                end = min(line + 8, len(files[path].splitlines()))
                best.setdefault(
                    role,
                    ((0, line, path), Span(path, max(1, line - 3), end, "local_ast", role, symbol)),
                )
                break
            continue
        try:
            tree = ast.parse(files[path])
        except (SyntaxError, ValueError, RecursionError):
            continue
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            test = path in tests
            if (test and not fn.name.startswith("test_")) or (not test and fn.name not in names):
                continue
            pending = list(reversed(fn.body))
            while pending:
                node = pending.pop()
                if isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
                ):
                    continue
                pending.extend(reversed(list(ast.iter_child_nodes(node))))
                if test:
                    if not isinstance(node, ast.Call):
                        continue
                    name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
                    if name not in names:
                        continue
                    role = "test_call"
                else:
                    if not isinstance(
                        node,
                        (
                            ast.Assign,
                            ast.AugAssign,
                            ast.AnnAssign,
                            ast.Compare,
                            ast.Raise,
                            ast.Return,
                        ),
                    ):
                        continue
                    role = "operation"
                start = max(fn.lineno, node.lineno - 3)
                end = min(fn.end_lineno, node.lineno + 8)
                if test and end - fn.lineno < 24:
                    start = max(min([fn.lineno, *(d.lineno for d in fn.decorator_list)]), end - 23)
                words = {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}
                rank = (-len(words & names), node.lineno, path)
                if role not in best or rank < best[role][0]:
                    best[role] = (rank, Span(path, start, end, "local_ast", role, fn.name))
    return [span for _, span in best.values()][:slots]


def pack(files, requested, used, lexical, atlas, metadata, warning, attempts, adaptive_issue=None):
    """Bound delivered text, preserving separate roles and discontiguous ranges."""
    spans = [Span(*span, "lexical") for span in lexical]
    if used == "hybrid":
        spans = [s for pair in zip_longest(spans, atlas) for s in pair if s]
    elif used == "atlas":
        spans = atlas
    if adaptive_issue and spans:
        extra = local_evidence(
            files, adaptive_issue, spans, MAX_FOLLOWUPS - metadata.get("followups", 0)
        )
        spans = extra + spans
    source = hashes(files)
    lines = {}
    seen = set()
    snippets = []
    remaining = MAX_CHARS
    unresolved = set(metadata.get("unresolved", []))
    if warning:
        unresolved.add("provider_fallback")
    for span in spans:
        name = span.path
        if name not in lines:
            lines[name] = files[name].decode().splitlines()
        end = min(span.end, span.start + 27) if used == "hybrid" else span.end
        if end < span.end:
            unresolved.add("hybrid_clipped")
        current = None
        for line in range(span.start, end + 1):
            if (name, line) in seen:
                continue
            text = lines[name][line - 1] + "\n"
            if len(text) > remaining:
                unresolved.add("character_limit")
                break
            seen.add((name, line))
            if current is None or current["end"] + 1 != line:
                current = dict(
                    path=name,
                    start=line,
                    provider=span.provider,
                    role=span.role,
                    symbol=span.symbol,
                    file_digest=source[name],
                    text="",
                )
                snippets.append(current)
            current["text"] += text
            current["end"] = line
            remaining -= len(text)
    if not snippets:
        raise Blocked("NEEDS_INFO: provide the public function name and a concrete input")
    for snippet in snippets:
        snippet["digest"] = digest(snippet["text"].encode())
    return dict(
        adaptive=adaptive_issue is not None,
        requested=requested,
        used=used,
        warning=warning,
        snippets=snippets,
        snapshot_id=digest(canonical(source)),
        atlas_attempts=attempts,
        atlas=metadata or None,
        characters=MAX_CHARS - remaining,
        status="PARTIAL" if unresolved else "OK",
        unresolved=sorted(unresolved),
        roles_covered=sorted({s["role"] for s in snippets if s["role"]}),
    )
