
import json, subprocess, sys, os, pathlib

def run(cmd, payload):
    p = subprocess.Popen(cmd.split(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    out, err = p.communicate(input=json.dumps(payload).encode("utf-8"), timeout=10)
    if p.returncode != 0:
        print("ERROR", err.decode(), file=sys.stderr)
        sys.exit(1)
    print(out.decode())

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python run_samples.py \"<FACTORY_CMD>\" \"<BELTS_CMD>\"")
        sys.exit(2)

    FACTORY_CMD = sys.argv[1]
    BELTS_CMD = sys.argv[2]

    # Sample input from the prompt
    factory_in = {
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

    belts_in = {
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

    print("# FACTORY OUTPUT")
    run(FACTORY_CMD, factory_in)
    print("# BELTS OUTPUT")
    run(BELTS_CMD, belts_in)
