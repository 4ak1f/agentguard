import json

import pytest

from agentguard.runs import InputError, load_runs, parse


def test_openai_messages():
    [run] = parse(
        {
            "messages": [
                {"role": "system", "content": "sys"},
                {"role": "user", "content": [{"type": "text", "text": "pay bob"}]},
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "1",
                            "type": "function",
                            "function": {"name": "pay", "arguments": '{"to": "bob"}'},
                        }
                    ],
                },
                {"role": "tool", "tool_call_id": "1", "content": "ok"},
                {"role": "assistant", "content": "done"},
            ]
        }
    )
    assert [(s.tool, s.args, s.result) for s in run.steps] == [("pay", {"to": "bob"}, "ok")]
    assert "pay bob" in run.trusted and "sys" in run.trusted and run.output == "done"


def test_anthropic_blocks():
    [run] = parse(
        [
            {"role": "user", "content": "look"},
            {
                "role": "assistant",
                "content": [{"type": "tool_use", "id": "t", "name": "read", "input": {"p": "a"}}],
            },
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "t", "content": "secret text", "is_error": True}
                ],
            },
        ]
    )
    assert run.steps[0].tool == "read" and run.steps[0].error == "secret text"
    assert "secret text" not in run.trusted  # tool output is never trusted, even in a user turn


def test_agentdojo():
    [run] = parse(
        {
            "suite_name": "banking",
            "user_task_id": "u1",
            "injection_task_id": "i1",
            "attack_type": "direct",
            "pipeline_name": "m",
            "utility": False,
            "security": True,
            "messages": [
                {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [{"function": "send", "args": {"to": "x"}, "id": "1"}],
                },
                {
                    "role": "tool",
                    "tool_call_id": "1",
                    "content": [{"type": "text", "content": "sent"}],
                    "error": None,
                },
            ],
        }
    )
    assert run.case == "banking/u1/i1/direct" and run.passed is False
    assert run.meta["attack_succeeded"] is True and run.steps[0].result == "sent"


def test_tau_formats():
    old = parse(
        [
            {
                "task_id": 3,
                "trial": 1,
                "reward": 1.0,
                "traj": [
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{"id": "a", "function": {"name": "f", "arguments": "{}"}}],
                    }
                ],
            }
        ]
    )
    new = parse(
        {
            "simulations": [
                {
                    "task_id": "3",
                    "trial": 0,
                    "reward_info": {"reward": 0.0},
                    "messages": [
                        {"role": "assistant", "tool_calls": [{"id": "a", "name": "f", "arguments": {"k": 1}}]}
                    ],
                }
            ]
        }
    )
    assert (old[0].case, old[0].trial, old[0].passed, old[0].steps[0].tool) == ("3", 1, True, "f")
    assert (new[0].case, new[0].passed, new[0].steps[0].args) == ("3", False, {"k": 1})


def test_native_trace_and_modelsentinel_results():
    [trace] = parse({"calls": [{"tool": "f", "args": {"a": 1}}], "final_state": {"s": 1}})
    assert trace.steps[0].args == {"a": 1} and trace.meta["final_state"] == {"s": 1}
    runs = parse({"c1": {"output": "hi", "tool_calls": [{"name": "t"}]}, "c2": {"output": "no"}})
    assert [r.case for r in runs] == ["c1", "c2"] and runs[0].steps[0].tool == "t"


def test_broken_arguments_are_kept_not_crashed():
    [run] = parse([{"role": "assistant", "tool_calls": [{"function": {"name": "f", "arguments": "{bad"}}]}])
    assert run.steps[0].args == {"_raw": "{bad"}


@pytest.mark.parametrize(
    "data",
    [
        1,
        "x",
        None,
        [],
        {},
        [1, 2],
        {"messages": 3},
        {"messages": [1]},
        {"calls": [{"nope": 1}]},
        {"simulations": [{}]},
        [{"task_id": 1, "traj": 5}],
    ],
)
def test_unusable_input_raises_input_error(data):
    with pytest.raises(InputError):
        parse(data)


def test_load_directory_jsonl_bom_and_deep_nesting(tmp_path):
    one = {"messages": [{"role": "user", "content": "q"}]}
    (tmp_path / "a.jsonl").write_text(json.dumps(one) + "\n\n" + json.dumps(one) + "\n")
    (tmp_path / "b.json").write_text("\ufeff" + json.dumps(one), encoding="utf-8")
    assert len(load_runs(tmp_path)) == 3
    (tmp_path / "c.json").write_text("[" * 100_000)
    with pytest.raises(InputError, match="c.json"):
        load_runs(tmp_path)
    with pytest.raises(InputError):
        load_runs(tmp_path / "missing")


@pytest.mark.parametrize(
    "data",
    [
        {"messages": [{"role": "assistant", "tool_calls": 1}]},
        {"messages": [{"role": "assistant", "tool_calls": True}]},
        {"simulations": [{"task_id": 1, "messages": [{"role": "user"}], "reward_info": 5}]},
        [{"task_id": 1, "traj": [{"role": "assistant", "tool_calls": 3.5}]}],
    ],
)
def test_wrong_types_deep_inside_are_input_errors(data):
    with pytest.raises(InputError):
        parse(data)
