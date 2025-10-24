
import json, subprocess, os, pathlib

BELTS_CMD = os.environ.get("BELTS_CMD", "python belts/main.py")

def run_belts(inp):
    p = subprocess.Popen(BELTS_CMD.split(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(pathlib.Path(__file__).resolve().parents[1]))
    out, err = p.communicate(input=json.dumps(inp).encode("utf-8"), timeout=5)
    assert p.returncode == 0, err.decode()
    assert err in (b"", None), "No stderr allowed"
    return json.loads(out.decode())

def test_feasible_flow_with_bounds_and_caps():
    inp = {
      "edges": [
        {"from": "s1", "to": "a", "lo": 100, "hi": 200},
        {"from": "s2", "to": "a", "lo": 0, "hi": 500},
        {"from": "a", "to": "b", "lo": 0, "hi": 250},
        {"from": "b", "to": "sink", "lo": 0, "hi": 250},
        {"from": "a", "to": "sink", "lo": 0, "hi": 500}
      ],
      "sources": {"s1": 150, "s2": 100},
      "sink": "sink",
      "node_caps": {"a": {"cap": 400}}
    }
    out = run_belts(inp)
    assert out["status"] == "ok"
    assert abs(out["max_flow_per_min"] - 250) < 1e-6

def test_infeasible_cut_certificate():
    inp = {
      "edges": [
        {"from": "s1", "to": "a", "lo": 0, "hi": 100},
        {"from": "a", "to": "sink", "lo": 0, "hi": 50}
      ],
      "sources": {"s1": 100},
      "sink": "sink",
      "node_caps": {}
    }
    out = run_belts(inp)
    assert out["status"] == "infeasible"
    assert out["deficit"]["demand_balance"] > 0
    assert "a" in out["cut_reachable"]
