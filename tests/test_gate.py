import pytest

from agentguard.gate import GateError, check_cases, compare
from agentguard.runs import Run, Step


def runs(pattern):
    """pattern: {case: "1101"}"""
    return [Run(c, i, [], passed=ch == "1") for c, s in pattern.items() for i, ch in enumerate(s)]


def test_one_flaky_case_does_not_block():
    base = runs({f"c{i}": "11" for i in range(30)})
    cand = runs({**{f"c{i}": "11" for i in range(29)}, "c29": "10"})
    result = compare(base, cand)
    assert not result.blocked and result.worse == ["c29"]


def test_broad_drop_blocks_and_is_repeatable():
    base = runs({f"c{i}": "11" for i in range(30)})
    cand = runs({f"c{i}": "10" if i < 12 else "11" for i in range(30)})
    a, b = compare(base, cand), compare(base, cand)
    assert a.blocked and a.p_value == b.p_value < 0.05 and a.drop == pytest.approx(0.2)


def test_improvement_never_blocks():
    assert not compare(runs({"a": "00", "b": "00"}), runs({"a": "11", "b": "11"})).blocked


def test_critical_case_blocks_alone():
    base = runs({"a": "11", "b": "11"})
    result = compare(base, runs({"a": "11", "b": "10"}), critical=["b"])
    assert result.blocked and "b" in result.reasons[0]


def test_missing_cases_block_and_are_listed():
    result = compare(runs({"a": "1", "b": "1"}), runs({"a": "1"}))
    assert result.blocked and result.missing == ["b"]


def test_new_tools_are_reported():
    base = [Run("a", 0, [Step("read", {})], passed=True)]
    cand = [Run("a", 0, [Step("read", {}), Step("delete", {})], passed=True)]
    assert compare(base, cand).new_tools == ["delete"]


@pytest.mark.parametrize(
    "base,cand",
    [
        ([], []),
        (runs({"a": "1"}), []),
        (runs({"a": "1"}), runs({"z": "1"})),
        ([Run("a", 0, [])], [Run("a", 0, [])]),
    ],
)
def test_never_passes_on_unusable_input(base, cand):
    with pytest.raises(GateError):
        compare(base, cand)


def test_unknown_critical_case_is_an_error():
    with pytest.raises(GateError):
        compare(runs({"a": "1"}), runs({"a": "1"}), critical=["typo"])


def test_case_file_labels_runs():
    labelled = check_cases(
        [{"id": "a", "must_contain": ["ok"], "forbidden_tools": ["rm"]}],
        [Run("a", 0, [Step("rm", {})], output="OK")],
    )
    assert labelled[0].passed is False and "rm" in labelled[0].meta["failures"][0]
    with pytest.raises(GateError):
        check_cases([{"id": "a", "must_contian": ["x"]}], [])
    with pytest.raises(GateError):
        check_cases([{"id": "a", "must_contain": ["x"]}], [Run("zz", 0, [])])


def test_case_file_missing_run_fails():
    out = check_cases(
        [{"id": "a", "must_contain": ["x"]}, {"id": "b", "must_contain": ["x"]}],
        [Run("a", 0, [], output="x")],
    )
    assert {r.case: r.passed for r in out} == {"a": True, "b": False}
