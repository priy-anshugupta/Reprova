"""Pytest baselines for the fixed synthetic fixtures in comparison.py only."""

import json
from pathlib import Path

import hypothesis
import pytest
from comparison import FAMILIES, LABELS, fixture, oracle
from hypothesis import Phase, given, settings
from hypothesis import strategies as st

WORK = Path(".reprova/breadth")
INPUTS = json.loads((WORK / "inputs.json").read_bytes())
CASES = [(i, label) for i in range(len(FAMILIES)) for label in LABELS]
RESULTS = {}


def function(i, label):
    name, _, src = fixture(i, label)
    # Source is exclusively built-in arithmetic/list/string fixtures. No report or PR content.
    scope = {}
    exec(src, scope)
    return scope[name]


@pytest.mark.parametrize(("i", "label"), CASES)
@pytest.mark.parametrize("mode", ["examples", "same_inputs", "hypothesis"])
def test_candidate(i, label, mode):
    fn = function(i, label)

    def check(x):
        got = fn(x)
        want = oracle(i, x)
        assert type(got) is type(want) and got == want

    if mode == "hypothesis":
        strategy = st.integers(-30, 30)
        if i in (4, 5):
            strategy = st.text(alphabet=" aAbB\t\nÅ", max_size=8)
        if i == 6:
            strategy = st.lists(st.integers(0, 3), max_size=6)

        @settings(
            database=None, max_examples=50, derandomize=True, deadline=None, phases=[Phase.generate]
        )
        @given(strategy)
        def prop(x):
            check(x)

        prop()
    else:
        for x in FAMILIES[i][2:4] if mode == "examples" else INPUTS[fn.__name__]:
            check(x)


class Capture:
    @pytest.hookimpl(hookwrapper=True)
    def pytest_runtest_makereport(self, item, call):
        outcome = yield
        if call.when == "call":
            params = item.callspec.params
            if call.excinfo and call.excinfo.type is not AssertionError:
                raise RuntimeError("Unexpected fixture error")
            name = fixture(params["i"], params["label"])[0]
            RESULTS.setdefault(name, {})[params["mode"]] = outcome.get_result().failed


if __name__ == "__main__":
    code = pytest.main(
        [__file__, "-qq", "--tb=no", "--disable-warnings", "-p", "no:cacheprovider"],
        plugins=[Capture()],
    )
    if code != 1 or len(RESULTS) != len(CASES) or any(len(r) != 3 for r in RESULTS.values()):
        raise RuntimeError("Incomplete comparator run")
    versions = dict(pytest=pytest.__version__, hypothesis=hypothesis.__version__)
    (WORK / "pytest.json").write_text(
        json.dumps(dict(versions=versions, outcomes=RESULTS)), encoding="utf8"
    )
