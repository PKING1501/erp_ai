
#!/usr/bin/env python3
# Reads JSON on stdin, writes JSON on stdout. No extra prints.
# Deterministic LP-based solver for the "Factory Steady State" problem.
import sys, json, math
from typing import Dict, List, Tuple

TOL = 1e-9

# -------------------- Simplex Solver (Two-Phase, deterministic) --------------------
class SimplexResult:
    def __init__(self, status, x=None, obj=None, basis=None):
        self.status = status  # "optimal", "infeasible", "unbounded"
        self.x = x or []
        self.obj = obj
        self.basis = basis or []

def _pivot(tableau, basis, row, col):
    # Normalize pivot row
    piv = tableau[row][-1-col] if False else tableau[row][col]
    if abs(piv) <= 0.0:
        return False
    factor = piv
    inv = 1.0 / factor
    tableau[row] = [v * inv for v in tableau[row]]
    # Zero out column in other rows
    m = len(tableau)
    n = len(tableau[0]) - 1  # last column is RHS
    for r in range(m):
        if r == row:
            continue
        coeff = tableau[r][col]
        if coeff != 0.0:
            tableau[r] = [tableau[r][c] - coeff * tableau[row][c] for c in range(n+1)]
    basis[row-1] = col  # objective row is 0, constraints start at row 1
    return True

def _choose_entering_column(obj_row):
    # Bland's rule: smallest index with negative reduced cost (strict < -TOL)
    # obj_row excludes RHS (the last element). Reduced costs are the coefficients on the objective row.
    n = len(obj_row) - 1
    for j in range(n):
        if obj_row[j] < -TOL:
            return j
    return None

def _choose_leaving_row(tableau, col):
    # Ratio test: min RHS / a_ij for a_ij > TOL. Break ties by smallest row index.
    m = len(tableau) - 1  # number of constraints
    best_row = None
    best_ratio = None
    for i in range(1, m+1):
        a = tableau[i][col]
        if a > TOL:
            rhs = tableau[i][-1]
            ratio = rhs / a
            if ratio < -TOL:
                # shouldn't happen in correct tableau, ignore numerically bad rows
                continue
            if best_row is None or ratio < best_ratio - 1e-15 or (abs(ratio - best_ratio) <= 1e-15 and i < best_row):
                best_row = i
                best_ratio = ratio
    return best_row

class LP:
    def __init__(self, A, b, c, var_names=None, basic_vars=None):
        # Standard form: minimize c^T x, s.t. A x = b, x >= 0
        # A: m x n, b: m, c: n
        self.A = [row[:] for row in A]
        self.b = b[:]
        self.c = c[:]
        self.m = len(b)
        self.n = len(c)
        self.var_names = var_names[:] if var_names else [f"x{j}" for j in range(self.n)]
        self.basic_vars = basic_vars[:] if basic_vars else []
        assert all(len(row) == self.n for row in self.A)
    
    def _build_tableau(self, c):
        # Tableau with objective row first. Minimize: c^T x.
        # Objective row stores reduced costs: z - c^T, initial will be set using current basis.
        m, n = self.m, self.n
        # Rows: objective + constraints
        T = []
        # Initialize objective row: -c, RHS 0
        obj_row = [-cj for cj in c] + [0.0]
        T.append(obj_row)
        # Constraint rows: [A_i | b_i]
        for i in range(m):
            T.append(self.A[i][:] + [self.b[i]])
        # If we have a basis, make objective row consistent: z - c^T + sum(c_b * row_i)
        if self.basic_vars:
            for i, bv in enumerate(self.basic_vars, start=1):
                cb = c[bv]
                if abs(cb) > 0.0:
                    row_i = T[i]
                    T[0] = [T[0][j] + cb * row_i[j] for j in range(n+1)]
        return T
    
    def _two_phase_simplex(self):
        m, n = self.m, self.n
        # Identify rows that do NOT have an obvious basic var (i.e., unit column with RHS >= 0)
        # We'll add artificial variables for all rows, then immediately eliminate for rows that already have a unit slack in basis.
        # Simpler: add one artificial variable for every row; then set its cost to 1 and run Phase I starting with artificial basis.
        # But to start with feasible basis, we must ensure RHS >= 0. If b_i < 0, multiply row by -1 before adding artificial.
        # We'll perform a preprocessing to ensure b >= 0.
        A = [row[:] for row in self.A]
        b = self.b[:]
        sign = [1]*m
        for i in range(m):
            if b[i] < 0:
                b[i] = -b[i]
                sign[i] = -1
                A[i] = [-aij for aij in A[i]]
        # Augment with artificial variables
        art_start = n
        n_total = n + m
        A_art = [row + [0.0]*m for row in A]
        for i in range(m):
            A_art[i][n + i] = 1.0  # artificial var for row i
        # Build Phase I LP
        lp_phase1 = LP(A_art, b, [0.0]*n + [1.0]*m)
        # Initial basis is the artificial variables
        basis = [n + i for i in range(m)]
        lp_phase1.basic_vars = basis[:]
        # Build tableau and iterate pivots to eliminate artificial variables from objective row
        tableau = lp_phase1._build_tableau(lp_phase1.c)
        # Now simplex iterations for Phase I
        while True:
            entering = _choose_entering_column(tableau[0])
            if entering is None:
                break  # optimal for Phase I
            leaving = _choose_leaving_row(tableau, entering)
            if leaving is None:
                # Unbounded in Phase I shouldn't occur; treat as infeasible
                return SimplexResult("infeasible")
            _pivot(tableau, basis, leaving, entering)
        # Check feasibility
        obj_value_phase1 = tableau[0][-1]
        if obj_value_phase1 > TOL:
            return SimplexResult("infeasible")
        # We have a feasible basis but contains artificial vars; eliminate them
        # Remove artificial columns; but first, if any artificial var is in basis, pivot it out.
        # Identify artificial vars in basis
        for i in range(1, m+1):
            bv = basis[i-1]
            if bv >= n:
                # Try to find a non-zero in row i among real vars to pivot in
                pivot_col = None
                for j in range(n):
                    if abs(tableau[i][j]) > TOL:
                        pivot_col = j
                        break
                if pivot_col is None:
                    # Row is 0 = RHS; if RHS is zero, it's redundant. Leave basis var as artificial; we'll drop later.
                    continue
                _pivot(tableau, basis, i, pivot_col)
        # Now drop artificial columns by constructing a new tableau with only real vars.
        # Extract current A,b from tableau for real variables
        # tableau rows: m+1 x (n+m + 1). We want first n columns and RHS.
        new_tableau = []
        for r in range(len(tableau)):
            new_row = tableau[r][:n] + [tableau[r][-1]]
            new_tableau.append(new_row)
        # Update basis to remove artificial indices; they should be in 0..n-1 now
        new_basis = [bv for bv in basis]
        # Phase II with original cost c (self.c) using the feasible basis captured by new_tableau/new_basis
        # Build LP object for Phase II
        lp_phase2 = LP(self.A, self.b, self.c)
        # Reconstruct A,b from (possibly sign-flipped) rows; need to revert sign flips we applied earlier
        # However, since phase I produced a feasible combination for the original equations (after flips),
        # we can directly set the tableau for Phase II using the basis information captured.
        # We'll compute Phase II tableau freshly and then replace its basis rows to align with new_basis rows.
        # Instead of messing with matrices, rebuild basis by inspecting which columns have a unit vector.
        # Detect final basis from new_tableau: a column j is basic if it has a single 1 and zeros elsewhere.
        basis_cols = []
        for i in range(1, m+1):
            # Identify basis var for row i as the index of the 1 in row i among columns 0..n-1
            col_idx = None
            for j in range(n):
                if abs(new_tableau[i][j] - (1.0 if j not in basis_cols else 0.0)) <= 1e-12 and abs(new_tableau[i][j] - 1.0) <= 1e-12:
                    # Candidate; but ensure column is otherwise zeros (off-diagonal near zero)
                    ok = True
                    for r in range(1, m+1):
                        if r == i:
                            continue
                        if abs(new_tableau[r][j]) > 1e-12:
                            ok = False
                            break
                    if ok:
                        col_idx = j
                        break
            if col_idx is None:
                # Fallback: use the known basis from earlier if available
                col_idx = basis[i-1] if basis[i-1] < n else 0
            basis_cols.append(col_idx)
        lp_phase2.basic_vars = basis_cols[:]
        # Now build Phase II tableau
        tableau2 = lp_phase2._build_tableau(lp_phase2.c)
        # Run simplex to optimality
        basis2 = lp_phase2.basic_vars[:]
        while True:
            entering = _choose_entering_column(tableau2[0])
            if entering is None:
                break  # optimal
            leaving = _choose_leaving_row(tableau2, entering)
            if leaving is None:
                return SimplexResult("unbounded")
            _pivot(tableau2, basis2, leaving, entering)
        # Extract solution
        sol = [0.0]*n
        for i in range(1, m+1):
            bj = basis2[i-1]
            if 0 <= bj < n:
                sol[bj] = tableau2[i][-1]
        obj_val = tableau2[0][-1]
        return SimplexResult("optimal", x=sol, obj=obj_val, basis=basis2)

def solve_lp(A, b, c, var_names=None):
    lp = LP(A, b, c, var_names=var_names)
    res = lp._two_phase_simplex()
    return res

# -------------------- Factory Problem Modeling --------------------

def read_input():
    data = json.load(sys.stdin)
    return data

def build_factory_lp(data, target_rate=None, maximize_rate=False):
    machines = data.get("machines", {})
    recipes = data.get("recipes", {})
    modules = data.get("modules", {})
    limits = data.get("limits", {})
    raw_caps = (limits.get("raw_supply_per_min") or {})
    max_machines = (limits.get("max_machines") or {})
    target = data.get("target", {})
    target_item = target.get("item")
    requested_rate = float(target.get("rate_per_min", 0.0))

    # Machine modifiers
    speed_mul = {}
    prod_mul = {}
    for mname, minfo in machines.items():
        mod = modules.get(mname, {})
        spd = float(mod.get("speed", 0.0))
        prd = float(mod.get("prod", 0.0))
        speed_mul[mname] = 1.0 + spd
        prod_mul[mname] = 1.0 + prd

    # Collect items
    items_set = set()
    produced_set = set()
    for rname, rinfo in recipes.items():
        ins = rinfo.get("in", {})
        outs = rinfo.get("out", {})
        for k, v in (ins or {}).items():
            items_set.add(k)
        for k, v in (outs or {}).items():
            items_set.add(k)
            produced_set.add(k)
    if target_item:
        items_set.add(target_item)
    # Determine raw items: those listed in raw_caps OR not produced by any recipe but used somewhere
    raw_items = set(raw_caps.keys())
    for it in items_set:
        if it not in produced_set:
            raw_items.add(it)
    raw_items = set(sorted(raw_items))
    items_sorted = sorted(items_set)

    # Variables order:
    # x_r for each recipe in sorted order
    recipe_names = sorted(recipes.keys())
    R = len(recipe_names)
    # s_i (raw consumption) for raw items sorted by name
    raw_names = sorted(list(raw_items))
    S = len(raw_names)
    # We'll optionally include Rvar (target rate variable) when maximize_rate=True
    has_Rvar = maximize_rate

    var_names = []
    var_index = {}
    for idx, rname in enumerate(recipe_names):
        var_names.append(f"x::{rname}")
        var_index[f"x::{rname}"] = idx
    for jdx, iname in enumerate(raw_names):
        var_names.append(f"s_raw::{iname}")
        var_index[f"s_raw::{iname}"] = R + jdx
    if has_Rvar:
        var_names.append("R_target")
        var_index["R_target"] = R + S

    n_vars = len(var_names)

    # Build coefficients for item balance equations
    # For each recipe r and item i: coeff = effective_out(i) - in(i)
    # effective_out(i) factors productivity of the recipe's machine type.
    # eff crafts/min for machine usage
    eff_crafts = {}
    out_eff = {}  # (r,i) -> coeff
    in_plain = {}
    for rname in recipe_names:
        rinfo = recipes[rname]
        m = rinfo["machine"]
        base_crafts_per_min = float(machines[m]["crafts_per_min"])
        time_s = float(rinfo["time_s"])
        spd = speed_mul.get(m, 1.0)
        prd = prod_mul.get(m, 1.0)
        eff_crafts[rname] = base_crafts_per_min * spd * 60.0 / time_s
        outs = rinfo.get("out", {}) or {}
        ins = rinfo.get("in", {}) or {}
        for i, q in outs.items():
            out_eff[(rname, i)] = float(q) * prd
        for i, q in ins.items():
            in_plain[(rname, i)] = float(q)

    # Build A_eq x = b_eq rows
    A = []
    b = []

    # 1) Item balance rows
    for i in items_sorted:
        row = [0.0] * n_vars
        # Sum over recipes
        for rname in recipe_names:
            coeff = 0.0
            if (rname, i) in out_eff:
                coeff += out_eff[(rname, i)]
            if (rname, i) in in_plain:
                coeff -= in_plain[(rname, i)]
            row[var_index[f"x::{rname}"]] = coeff
        # raw consumption variable if i is raw: + s_i
        if i in raw_items:
            row[var_index[f"s_raw::{i}"]] = 1.0
        # target variable if i == target_item and maximize_rate is True: - R
        rhs = 0.0
        if i == target_item:
            if maximize_rate:
                # Sum(...) - R = 0
                row[var_index["R_target"]] = -1.0
                rhs = 0.0
            else:
                # Sum(...) = target_rate
                rhs = requested_rate if target_rate is None else float(target_rate)
        else:
            # For intermediates and raws: RHS 0
            rhs = 0.0
        A.append(row)
        b.append(rhs)

    # 2) Machine capacity inequalities: sum x_r / eff_r ≤ max_machines[m]
    # We'll convert to equalities with slack variables appended
    # We'll collect inequality rows first to add slacks deterministically
    ineq_rows = []
    slack_names = []
    # Group recipes by machine
    recipes_by_machine = {}
    for rname in recipe_names:
        m = recipes[rname]["machine"]
        recipes_by_machine.setdefault(m, []).append(rname)
    machine_names = sorted(recipes_by_machine.keys())
    for mname in machine_names:
        cap = float(max_machines.get(mname, float('inf')))
        if math.isinf(cap):
            continue
        row = [0.0] * n_vars
        for rname in recipes_by_machine[mname]:
            row[var_index[f"x::{rname}"]] = 1.0 / eff_crafts[rname]
        ineq_rows.append((row, cap, f"slack_mach::{mname}"))
        slack_names.append(f"slack_mach::{mname}")

    # 3) Raw consumption caps: s_i ≤ cap_i
    for i in raw_names:
        cap = float(raw_caps.get(i, 0.0))
        row = [0.0] * n_vars
        if i in raw_items:
            row[var_index[f"s_raw::{i}"]] = 1.0
            ineq_rows.append((row, cap, f"slack_rawcap::{i}"))
            slack_names.append(f"slack_rawcap::{i}")

    # Append slacks as new variables to convert inequalities to equalities
    # For each ineq row: row * x + s = cap
    slack_index = {}
    for sname in slack_names:
        var_index[sname] = len(var_index)
        var_names.append(sname)
    # Extend existing A rows with zeros for slacks
    for r in range(len(A)):
        A[r].extend([0.0]*len(slack_names))
    # Add inequality rows as new equalities
    for idx, (row, cap, sname) in enumerate(ineq_rows):
        full_row = row[:] + [0.0]*len(slack_names)
        full_row[n_vars + idx] = 1.0  # its slack variable
        A.append(full_row)
        b.append(cap)
    # Now update problem size
    n_total = len(var_names)

    # Objective c: minimize total machines used + tiny lexicographic tie-break
    # c for recipe vars: 1/eff + eps_rank; for raw s_i: small epsilon to determinize; slacks: 0
    c = [0.0]*n_total
    # Primary machine usage weight
    for rrank, rname in enumerate(recipe_names):
        c[var_index[f"x::{rname}"]] = 1.0/eff_crafts[rname] + (1e-12 * (rrank+1))
    for jrank, iname in enumerate(raw_names):
        c[var_index[f"s_raw::{iname}"]] = 1e-15 * (jrank+1)  # tiny to determinize
    # R_target objective coefficient for maximize_rate phase: if present, minimize -R -> c[R] = -1
    if has_Rvar:
        c[var_index["R_target"]] = -1.0
    # Slacks have zero cost

    # Build and return LP
    return {
        "A": A,
        "b": b,
        "c": c,
        "var_names": var_names,
        "var_index": var_index,
        "recipe_names": recipe_names,
        "raw_names": raw_names,
        "machines": machines,
        "recipes": recipes,
        "eff_crafts": eff_crafts,
        "raw_caps": raw_caps,
        "max_machines": max_machines,
        "target_item": target_item,
        "requested_rate": requested_rate,
        "maximize_rate": maximize_rate
    }

def solve_factory(data):
    # Phase 1: Try to meet the requested target exactly and minimize machine count
    model = build_factory_lp(data, target_rate=data.get("target", {}).get("rate_per_min", 0.0), maximize_rate=False)
    res = solve_lp(model["A"], model["b"], model["c"], var_names=model["var_names"])
    if res.status == "optimal":
        # Extract per-recipe x and per-raw s
        x = {r: 0.0 for r in model["recipe_names"]}
        sraw = {i: 0.0 for i in model["raw_names"]}
        for j, name in enumerate(model["var_names"]):
            val = res.x[j] if j < len(res.x) else 0.0
            if name.startswith("x::"):
                rname = name.split("::",1)[1]
                if val < TOL:
                    val = 0.0
                x[rname] = val
            elif name.startswith("s_raw::"):
                iname = name.split("::",1)[1]
                if val < TOL:
                    val = 0.0
                sraw[iname] = val
        # Machine counts
        per_machine = {}
        for m in sorted(model["machines"].keys()):
            per_machine[m] = 0.0
        for rname, val in x.items():
            m = model["recipes"][rname]["machine"]
            per_machine[m] = per_machine.get(m, 0.0) + (val / model["eff_crafts"][rname])
        # Trim near-zero
        per_machine = {k: (0.0 if abs(v) < TOL else v) for k,v in per_machine.items()}
        # Prepare outputs
        out = {
            "status": "ok",
            "per_recipe_crafts_per_min": {rn: x[rn] for rn in sorted(x.keys())},
            "per_machine_counts": {mn: per_machine[mn] for mn in sorted(per_machine.keys())},
            "raw_consumption_per_min": {iname: sraw.get(iname, 0.0) for iname in sorted(sraw.keys())}
        }
        return out
    # Infeasible: find max feasible target rate R_max by maximizing R
    model2 = build_factory_lp(data, maximize_rate=True)
    res2 = solve_lp(model2["A"], model2["b"], model2["c"], var_names=model2["var_names"])
    R_idx = model2["var_index"]["R_target"]
    max_R = 0.0
    if res2.status == "optimal":
        max_R = res2.x[R_idx] if R_idx < len(res2.x) else 0.0
        if max_R < TOL:
            max_R = 0.0
    # Bottleneck hints: which constraints are tight at R_max?
    hints = []
    # Reconstruct solution x,s from res2 if available
    x2 = {r: 0.0 for r in model2["recipe_names"]}
    s2 = {i: 0.0 for i in model2["raw_names"]}
    if res2.status == "optimal":
        for j, name in enumerate(model2["var_names"]):
            val = res2.x[j] if j < len(res2.x) else 0.0
            if name.startswith("x::"):
                rname = name.split("::",1)[1]
                if val < TOL:
                    val = 0.0
                x2[rname] = val
            elif name.startswith("s_raw::"):
                iname = name.split("::",1)[1]
                if val < TOL:
                    val = 0.0
                s2[iname] = val
    # Machine caps tight
    # Compute usage
    usage = {}
    for rname, val in x2.items():
        m = model2["recipes"][rname]["machine"]
        usage[m] = usage.get(m, 0.0) + (val / model2["eff_crafts"][rname])
    for m, cap in model2["max_machines"].items():
        cap = float(cap)
        if usage.get(m, 0.0) >= cap - 1e-9:
            hints.append(f"{m} cap")
    # Raw caps tight
    for i, cap in model2["raw_caps"].items():
        cap = float(cap)
        if s2.get(i, 0.0) >= cap - 1e-9:
            hints.append(f"{i} supply")
    # Missing production path
    target_item = model2["target_item"]
    has_producer = any((target_item in (model2["recipes"][r].get("out") or {})) for r in model2["recipes"])
    if not has_producer and max_R <= TOL:
        hints.append("no production path for target")
    out = {
        "status": "infeasible",
        "max_feasible_target_per_min": max_R,
        "bottleneck_hint": sorted(set(hints))
    }
    return out

def main():
    data = read_input()
    out = solve_factory(data)
    # Deterministic ordering
    print(json.dumps(out, sort_keys=True, separators=(",", ":")))

if __name__ == "__main__":
    main()
