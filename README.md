
# Part 2 — Factory & Belts

This package contains two deterministic command‑line tools:

- `factory/main.py` — steady‑state factory solver with modules, cycles and caps
- `belts/main.py` — bounded max‑flow with lower bounds and node throughput caps

Both programs **read a single JSON object from stdin** and **write a single JSON object to stdout**. There is **no extraneous output**. For identical inputs the outputs are identical (tie‑breaks are fixed lexicographically). Each test finishes in ≤2 seconds on a laptop.

---

## A) Factory — steady state with cycles

### Modeling
Variables:
- `x_r ≥ 0` — crafts/min for every recipe `r`.
- `s_i ≥ 0` — raw consumption/min for every raw item `i` (net draw from outside the factory).
- (Phase‑2 for infeasibility) `R ≥ 0` — target production rate when maximizing the feasible rate.

**Machine speed & productivity** (per machine type, not per recipe):
- `eff_crafts_per_min(r) = machines[m].crafts_per_min * (1 + speed_m) * 60 / time_s(r)` where `m = recipes[r].machine`.
- Productivity multiplies **outputs only**: `out_eff[r, i] = recipe.out[i] * (1 + prod_m)`.

**Conservation (steady state)**  
For each item `i`:
```
∑_r out_eff[r,i] * x_r  −  ∑_r in[r,i] * x_r  + s_i(raw)  −  (i==target ? R : 0) = b_i
```
where:
- For intermediates: `b_i = 0` and `s_i` is absent.
- For raw items: `s_i` **is present** and the equality is `… + s_i = 0` (net consumption only).
- For the target item: if solving a fixed target, `R` is omitted and RHS equals the requested rate; if maximizing, we include `−R` on LHS and RHS `= 0`.

**Caps**
- Raw supply caps: `0 ≤ s_i ≤ raw_cap[i]`.
- Machine caps: for machine type `m`  
  `∑_{r uses m} x_r / eff_crafts_per_min(r) ≤ max_machines[m]`.

**Objective**
- Feasible case: **minimize total machines used**  
  `min  ∑_r x_r / eff_crafts_per_min(r)`.
  Ties are deterministically broken by adding tiny lexicographic weights to recipe variables (and even tinier to raw variables).
- Infeasible case: **maximize `R`** (the achievable rate for the target item) under the same constraints.

The problem is a linear program. I implement a small, deterministic, two‑phase simplex (Bland’s rule) that supports:
- equalities `A x = b`, `x ≥ 0`,
- “≤” via explicit slack variables,
- Phase I with artificial variables to find a feasible basis,
- Phase II to optimize, or a separate **maximize‑R** pass when the requested rate is infeasible.

### Cycles & byproducts
All items — including cyclic intermediates and byproducts — appear in the same conservation equations. The LP naturally balances them: the RHS for all intermediates is `0` so every intermediate’s net production equals its net consumption.

### Determinism & tolerances
- Pivot selection: Bland’s rule (smallest index) for entering and leaving variables.
- Numeric tolerance: `1e-9` for feasibility checks and output clamping.
- Sorted JSON keys on output.

### Infeasibility reporting
If the exact target is infeasible, the program solves a second LP that **maximizes the target rate `R`** under all caps. Bottleneck hints are reported from tight constraints at that optimum:
- saturated machine caps → `"assembler_1 cap"`, …
- saturated raw inputs → `"iron_ore supply"`, …
- if no recipe produces the target: `"no production path for target"`.

---

## B) Belts — lower bounds, node caps, single sink

### Input schema
```jsonc
{
  "edges": [
    {"from": "u", "to": "v", "lo": 0, "hi": 100},  // lower/upper bounds (items/min)
    ...
  ],
  "sources": {"s1": 150, "s2": 100},               // fixed supplies per source
  "sink": "t",                                      // single sink node
  "node_caps": {                                    // optional throughput caps; min(in, out, cap)
    "a": {"cap": 400},
    "b": {"in": 300},
    "c": {"out": 250}
  }
}
```
All numbers are items/min. Omitted `lo` defaults to `0`. Omitted `hi` is treated as “infinite”.

### Method
1. **Node capacity** — for every capped node `v` (except sources and the sink), split it into `v#in → v#out` with capacity equal to the throughput cap (the min of `{cap, in, out}` if several are provided). Redirect all incoming edges to `v#in` and all outgoing from `v#out`.
2. **Lower bounds** — for each edge `(u→v)` with `lo, hi`, reduce capacity to `hi − lo` and keep a node‑imbalance `Δ[v] += lo`, `Δ[u] −= lo`.
3. **Feasibility (bounds only)** — add super‑source `s*` to every node with `Δ>0` and every node with `Δ<0` to super‑sink `t*`, with respective capacities. Run max‑flow (`Edmonds–Karp`) from `s*` to `t*`. If all `s*` edges are saturated, low‑bounds are feasible; otherwise report an **infeasible** certificate with the reachable cut, deficit, and tight edges.
4. **Main flow** — build the residual network of the transformed graph after Step 3, then:
   - connect a new super‑source `S0` to each real source with capacity equal to its **fixed supply**,
   - connect the real sink to a new super‑sink `T0` with capacity equal to total supply,
   - run max‑flow from `S0` to `T0`,
   - reconstruct original flows as `f = lo + f_lb + f_added − f_canceled`.
   If the total flow `<` total supply, return **infeasible** with the source‑side cut and a list of tight edges/nodes.

### Determinism & tolerances
- BFS neighbor iteration is lexicographic to produce deterministic augmenting paths.
- Tolerance `1e-9` for comparisons.
- Sorted JSON keys on output.

### Complexity
Edmonds–Karp is `O(V * E^2)`; the expected test sizes are small and finish well under 2 seconds.

---

## Edge cases
- Disconnected components are handled: unmet supplies produce a clean infeasibility certificate.
- Degenerate or redundant recipes/edges don’t affect correctness.
- Infinite capacities are internally capped by a safe bound (sum of supplies + finite highs + 1) for numerical stability.

---

## File layout
```
part2_assignment/
├─ factory/
│  └─ main.py
├─ belts/
│  └─ main.py
├─ tests/
│  ├─ test_factory.py
│  └─ test_belts.py
├─ run_samples.py
├─ README.md
└─ RUN.md
```
