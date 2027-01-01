import http.client
import json
import threading

import pytest

from agentguard import service
from agentguard.cli import main
from agentguard.server import make_server


def chat(ok=True, tool="read"):
    return (
        {
            "messages": [
                {"role": "user", "content": "go"},
                {"role": "assistant", "tool_calls": [{"id": "1", "name": tool, "arguments": {}}]},
            ],
            "case": "c",
        }
        if ok
        else {"messages": []}
    )


def results(pattern):
    return {
        "simulations": [
            {
                "task_id": f"t{i}",
                "trial": j,
                "reward_info": {"reward": float(ch)},
                "messages": [{"role": "user", "content": "x"}],
            }
            for i, s in enumerate(pattern)
            for j, ch in enumerate(s)
        ]
    }


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_check_any_format_and_json_report(tmp_path, capsys):
    log = write(tmp_path / "log.json", chat())
    policy = write(tmp_path / "p.json", {"allowed_tools": []})
    assert main(["check", log, "--policy", policy, "--json", str(tmp_path / "r.json")]) == 1
    report = json.loads((tmp_path / "r.json").read_text())
    assert report["flagged"] == 1 and report["runs"][0]["violations"][0]["rule"] == "not_allowed"
    assert "not allowed" in capsys.readouterr().out


def test_unreadable_file_exits_2_unless_skipped(tmp_path, capsys):
    (tmp_path / "logs").mkdir()
    write(tmp_path / "logs" / "a.json", chat())
    write(tmp_path / "logs" / "b.json", chat(ok=False))
    policy = write(tmp_path / "p.json", {})
    assert main(["check", str(tmp_path / "logs"), "--policy", policy]) == 2
    assert main(["check", str(tmp_path / "logs"), "--policy", policy, "--skip-unreadable"]) == 0
    assert "skipped 1" in capsys.readouterr().err


def test_learn_then_check(tmp_path, capsys):
    log = write(tmp_path / "log.json", chat())
    assert main(["learn", log, "-o", str(tmp_path / "p.json")]) == 0
    assert main(["check", log, "--policy", str(tmp_path / "p.json")]) == 0
    bad = write(tmp_path / "bad.json", chat(tool="delete"))
    assert main(["check", bad, "--policy", str(tmp_path / "p.json")]) == 1
    capsys.readouterr()


def test_gate_cli(tmp_path, capsys):
    base = write(tmp_path / "a.json", results(["11"] * 20))
    good = write(tmp_path / "b.json", results(["11"] * 19 + ["10"]))
    bad = write(tmp_path / "c.json", results(["00"] * 8 + ["11"] * 12))
    assert main(["gate", "--baseline", base, "--candidate", good]) == 0
    assert main(["gate", "--baseline", base, "--candidate", bad, "--json", str(tmp_path / "g.json")]) == 1
    assert json.loads((tmp_path / "g.json").read_text())["blocked"] is True
    assert main(["gate", "--baseline", base, "--candidate", good, "--critical", "t19"]) == 1
    assert main(["gate", "--baseline", base, "--candidate", str(tmp_path / "nope.json")]) == 2
    assert "GATE: BLOCKED" in capsys.readouterr().out


def test_gate_with_policy_labels_unlabelled_runs(tmp_path, capsys):
    base = write(tmp_path / "a.json", chat())
    cand = write(tmp_path / "b.json", chat(tool="delete"))
    policy = write(tmp_path / "p.json", {"allowed_tools": ["read"]})
    assert main(["gate", "--baseline", base, "--candidate", cand]) == 2  # no labels: never pass
    assert main(["gate", "--baseline", base, "--candidate", cand, "--policy", policy, "--critical", "c"]) == 1
    capsys.readouterr()


def test_analyze_caps_detail_but_counts_everything():
    files = [{"name": "a.json", "text": json.dumps(results(["1"] * (service.DETAIL_LIMIT + 5)))}]
    out = service.analyze(files, {})
    assert out["total"] == service.DETAIL_LIMIT + 5 and len(out["runs"]) == service.DETAIL_LIMIT


def test_examples_are_real_and_usable():
    names = [e["id"] for e in service.examples()]
    assert {"injection", "gate"} <= set(names)
    injection = service.example("injection")
    out = service.analyze(injection["files"], injection["policy"])
    assert out["flagged"] >= 1 and injection["source"]
    gate = service.example("gate")
    assert service.gate(gate["baseline"], gate["candidate"], {})["cases"]


@pytest.fixture
def server():
    instance = make_server(0)
    threading.Thread(target=instance.serve_forever, daemon=True).start()
    yield instance.server_address[1]
    instance.shutdown()


def request(port, method, path, body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.request(method, path, body, headers or {})
    response = connection.getresponse()
    return response.status, response.read(), response.headers


JSON = {"Content-Type": "application/json"}


def test_server_analyze_and_errors(server):
    body = json.dumps({"files": [{"name": "a.json", "text": json.dumps(chat())}], "policy": {}})
    status, data, headers = request(server, "POST", "/api/analyze", body, JSON)
    assert status == 200 and json.loads(data)["total"] == 1
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    for bad in [
        "{",
        "[]",
        '{"files": 3}',
        json.dumps({"files": [{"name": "a", "text": "nope"}]}),
        json.dumps({"files": [{"name": "a.json", "text": "[" * 100000}]}),
        json.dumps({"files": [], "policy": {"bad": 1}}),
    ]:
        status, data, _ = request(server, "POST", "/api/analyze", bad, JSON)
        assert status == 400 and json.loads(data)["error"]


def test_server_refuses_other_sites_and_paths(server):
    assert request(server, "POST", "/api/analyze", "{}", {"Content-Type": "text/plain"})[0] == 415
    assert request(server, "GET", "/api/examples", headers={"Host": "evil.example"})[0] == 403
    assert request(server, "GET", "/../../pyproject.toml")[0] in (403, 404)
    assert request(server, "GET", "/..%2f..%2fserver.py")[0] in (403, 404)
    assert request(server, "GET", "/api/examples/..%2f..")[0] == 404
    too_big = {**JSON, "Content-Length": str(10**10)}
    assert request(server, "POST", "/api/gate", None, too_big)[0] == 413


def test_runs_as_a_module():
    import subprocess
    import sys

    done = subprocess.run([sys.executable, "-m", "agentguard", "--help"], capture_output=True, text=True)
    assert done.returncode == 0 and "gate" in done.stdout


def test_try_a_command_in_the_interface():
    got = service.inspect({"command": "rm -rf ~"})
    assert got["verdict"] == "deny" and got["findings"][0]["rule"] == "destructive_delete"
    assert service.inspect({"command": "ls"}) == {"verdict": "pass", "findings": []}
    assert service.inspect({"command": "git push -f"})["verdict"] == "ask"
    with pytest.raises(ValueError):
        service.inspect({"command": 5})


def test_scan_uploaded_sessions():
    text = json.dumps(
        {
            "messages": [
                {
                    "role": "assistant",
                    "tool_calls": [{"id": "1", "name": "bash", "arguments": {"command": "rm -rf ~"}}],
                }
            ]
        }
    )
    got = service.scan([{"name": "a.json", "text": text}, {"name": "bad.json", "text": "nope"}])
    assert got["sessions"][0]["calls"][0]["verdict"] == "deny"
    assert got["totals"] == {"sessions": 1, "calls": 1, "deny": 1, "ask": 0, "unreadable": 1}
    with pytest.raises(ValueError):
        service.scan([{"name": "bad.json", "text": "nope"}])


def test_incidents_ship_with_the_package_and_match_their_claims():
    incidents = service.incidents()
    assert len(incidents) == 8
    for item in incidents:
        assert item["url"].startswith("https://github.com/anthropics/claude-code/issues/")
        assert (service.inspect({"command": item["command"]})["verdict"] != "pass") == item["caught"]


def test_server_start_endpoints_stay_local(server):
    assert request(server, "GET", "/api/local")[0] == 200
    assert b"PreToolUse" in request(server, "GET", "/api/hook")[1]
    foreign = {**JSON, "Host": "evil.example"}
    assert request(server, "POST", "/api/scan-local", "{}", foreign)[0] == 403
    assert request(server, "POST", "/api/scan-local", "{}", {"Content-Type": "text/plain"})[0] == 415
