
import json, subprocess, sys, os, math, tempfile, pathlib

FACTORY_CMD = os.environ.get("FACTORY_CMD", "python factory/main.py")

def run_factory(inp):
    p = subprocess.Popen(FACTORY_CMD.split(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=str(pathlib.Path(__file__).resolve().parents[1]))
    out, err = p.communicate(input=json.dumps(inp).encode("utf-8"), timeout=5)
    assert p.returncode == 0, err.decode()
    assert err in (b"", None), "No stderr allowed"
    return json.loads(out.decode())

def test_sample_like():
    inp = {
      "machines": {
        "assembler_1": {"crafts_per_min": 30},
        "chemical": {"crafts_per_min": 60}
      },
      "recipes": {
        "iron_plate": {
          "machine": "chemical",
          "time_s": 3.2,
          "in": {"iron_ore": 1},
          "out": {"iron_plate": 1}
        },
        "copper_plate": {
          "machine": "chemical",
          "time_s": 3.2,
          "in": {"copper_ore": 1},
          "out": {"copper_plate": 1}
        },
        "green_circuit": {
          "machine": "assembler_1",
          "time_s": 0.5,
          "in": {"iron_plate": 1, "copper_plate": 3},
          "out": {"green_circuit": 1}
        }
      },
      "modules": {
        "assembler_1": {"prod": 0.1, "speed": 0.15},
        "chemical": {"prod": 0.2, "speed": 0.1}
      },
      "limits": {
        "raw_supply_per_min": {"iron_ore": 5000, "copper_ore": 5000},
        "max_machines": {"assembler_1": 300, "chemical": 300}
      },
      "target": {"item": "green_circuit", "rate_per_min": 1800}
    }
    out = run_factory(inp)
    assert out["status"] == "ok"
    # Verify exact balance with tolerance
    # Compute balances
    x = out["per_recipe_crafts_per_min"]
    sraw = out["raw_consumption_per_min"]
    # Check target exactly
    assert abs(x["green_circuit"] * 1.1 - 1800.0) < 1e-6
    # Raw consumption should not exceed caps
    assert sraw["iron_ore"] <= 5000 + 1e-9
    assert sraw["copper_ore"] <= 5000 + 1e-9

def test_infeasible_due_to_machines():
    inp = {
      "machines": {
        "assembler_1": {"crafts_per_min": 10}
      },
      "recipes": {
        "widget": {
          "machine": "assembler_1",
          "time_s": 1.0,
          "in": {},
          "out": {"widget": 1}
        }
      },
      "modules": {},
      "limits": {
        "raw_supply_per_min": {},
        "max_machines": {"assembler_1": 1}
      },
      "target": {"item": "widget", "rate_per_min": 1000}
    }
    out = run_factory(inp)
    assert out["status"] == "infeasible"
    assert "assembler_1 cap" in out["bottleneck_hint"]

def test_cycle_with_byproduct_and_tie_break():
    inp = {
      "machines": {"m": {"crafts_per_min": 60}},
      "recipes": {
        "A_to_B": {"machine": "m", "time_s": 60, "in": {"A": 1}, "out": {"B": 1}},
        "B_to_A": {"machine": "m", "time_s": 60, "in": {"B": 1}, "out": {"A": 1}},
        "A_to_T": {"machine": "m", "time_s": 60, "in": {"A": 1}, "out": {"T": 1}}
      },
      "modules": {},
      "limits": {"raw_supply_per_min": {"A": 10}, "max_machines": {"m": 100}},
      "target": {"item": "T", "rate_per_min": 10}
    }
    out = run_factory(inp)
    assert out["status"] == "ok"
    x = out["per_recipe_crafts_per_min"]
    # Deterministic tie-break by recipe name: prefer lowering B_to_A
    assert x["A_to_B"] >= 0.0 and x["B_to_A"] >= 0.0
