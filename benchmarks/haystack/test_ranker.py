from haystack import Document
from meta_field import MetaFieldRanker


def documents():
    return [Document(content="Hello", score=0.6, meta={"score": 5})]


def test_constructor():
    try:
        MetaFieldRanker(meta_field="score", weight=float("nan"))
    except ValueError as exc:
        assert "weight" in str(exc)
    else:
        raise AssertionError("constructor accepted NaN")


def check_override(mode):
    ranker = MetaFieldRanker(meta_field="score", ranking_mode=mode)
    try:
        ranker.run(documents=documents(), weight=float("nan"))
    except ValueError as exc:
        assert "weight" in str(exc)
    else:
        raise AssertionError("override accepted NaN")


def test_override():
    check_override("reciprocal_rank_fusion")


def test_linear():
    check_override("linear_score")


def test_finite_invalid():
    for weight in (-0.1, 1.1):
        try:
            MetaFieldRanker(meta_field="score", weight=weight)
        except ValueError as exc:
            assert "weight" in str(exc)
        else:
            raise AssertionError("accepted out-of-range weight")


def test_boundaries():
    for weight in (0.0, 0.5, 1.0):
        ranker = MetaFieldRanker(meta_field="score", weight=weight)
        result = ranker.run(documents=documents(), weight=weight)
        assert result["documents"][0].content == "Hello"
