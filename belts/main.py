
#!/usr/bin/env python3
# Reads JSON on stdin, writes JSON on stdout. No extra prints.
# Deterministic solver for "Belts with Bounds and Node Caps".
import sys, json, math
from collections import defaultdict, deque

TOL = 1e-9

def read_input():
    data = json.load(sys.stdin)
    return data

# -------------------- Max Flow (Edmonds-Karp) --------------------
class FlowNet:
    def __init__(self):
        self.adj = defaultdict(list)  # node -> list of neighbors
        self.cap = {}  # (u,v) -> capacity
        self.flow = defaultdict(float)  # (u,v) -> current flow

    def add_edge(self, u, v, capacity):
        if capacity < 0:
            capacity = 0.0
        if (u, v) not in self.cap:
            self.cap[(u, v)] = 0.0
            self.flow[(u, v)] = 0.0
            self.adj[u].append(v)
            self.adj[v].append(u)  # ensure reverse exist in adjacency
        self.cap[(u, v)] += capacity
        # Ensure reverse exists
        if (v, u) not in self.cap:
            self.cap[(v, u)] = 0.0
            self.flow[(v, u)] = 0.0

    def residual(self, u, v):
        return self.cap[(u, v)] - self.flow[(u, v)]

    def bfs(self, s, t):
        # Deterministic BFS: neighbors sorted lexicographically
        visited = set([s])
        parent = {s: None}
        q = deque([s])
        while q:
            u = q.popleft()
            # iterate neighbors sorted
            for v in sorted(self.adj[u], key=lambda x: str(x)):
                if v not in visited and self.residual(u, v) > TOL:
                    visited.add(v)
                    parent[v] = u
                    if v == t:
                        # Build path and bottleneck
                        path = []
                        cur = t
                        bottleneck = float('inf')
                        while parent[cur] is not None:
                            p = parent[cur]
                            path.append((p, cur))
                            bottleneck = min(bottleneck, self.residual(p, cur))
                            cur = p
                        path.reverse()
                        return path, bottleneck, visited
                    q.append(v)
        return None, 0.0, visited

    def max_flow(self, s, t):
        total = 0.0
        while True:
            path, bottleneck, visited = self.bfs(s, t)
            if not path:
                break
            # Augment
            for (u, v) in path:
                self.flow[(u, v)] += bottleneck
                self.flow[(v, u)] -= bottleneck
            total += bottleneck
        return total, visited

def solve_belts(data):
    # Input schema (documented in README):
    # {
    #   "edges": [{"from":"u","to":"v","lo":L,"hi":H}, ...],
    #   "sources": {"s1": 100, "s2": 200},
    #   "sink": "t",
    #   "node_caps": {"a": {"cap": 50}, "b": {"in": 40}, "c": {"out": 30}}  # optional
    # }
    edges = data.get("edges", [])
    sources = data.get("sources", {})
    sink = data.get("sink")
    node_caps = data.get("node_caps", {}) or {}

    # 1) Node splitting for caps (not applied to sources or sink)
    # throughput cap := min(cap, in_cap, out_cap) if present
    def throughput_cap(v):
        info = node_caps.get(v, {})
        vals = []
        if isinstance(info, dict):
            if "cap" in info:
                vals.append(float(info["cap"]))
            if "in" in info:
                vals.append(float(info["in"]))
            if "out" in info:
                vals.append(float(info["out"]))
        elif info is not None:
            vals.append(float(info))
        if not vals:
            return None
        return min(vals)
    # Build mapping in/out nodes
    all_nodes = set()
    for e in edges:
        all_nodes.add(e["from"])
        all_nodes.add(e["to"])
    all_nodes.update(sources.keys())
    if sink is not None:
        all_nodes.add(sink)

    in_node = {}
    out_node = {}
    split_edges = []
    for v in sorted(all_nodes, key=str):
        cap = throughput_cap(v)
        if cap is not None and (v not in sources) and (v != sink):
            vin = f"{v}#in"
            vout = f"{v}#out"
            in_node[v] = vin
            out_node[v] = vout
            # add internal edge vin -> vout with [0, cap]
            split_edges.append({"from": vin, "to": vout, "lo": 0.0, "hi": float(cap), "_internal": True, "_node": v})
        else:
            in_node[v] = v
            out_node[v] = v

    # Redirect original edges through in/out nodes
    new_edges = []
    for e in edges:
        u = out_node[e["from"]]
        v = in_node[e["to"]]
        lo = float(e.get("lo", 0.0))
        hi = float(e.get("hi", float('inf')))
        new_edges.append({"from": u, "to": v, "lo": lo, "hi": hi})
    new_edges += split_edges

    # 2) Lower bounds transform
    nodes = set()
    for e in new_edges:
        nodes.add(e["from"]); nodes.add(e["to"])
    # Build base network with capacities (hi-lo), and delta demands for lower bounds
    net = FlowNet()
    delta = defaultdict(float)
    # Edge storage for reconstruction
    edge_list = []  # list of ((u,v), lo, hi, meta_dict)
    for e in new_edges:
        u, v = e["from"], e["to"]
        lo = float(e.get("lo", 0.0))
        hi = float(e.get("hi", float('inf')))
        if math.isinf(hi):
            cap = float('inf')
        else:
            cap = max(hi - lo, 0.0)
        # Add capacity; if inf, choose a large sentinel (sum supplies + sum highs as bound)
        edge_list.append(((u, v), lo, hi, e))
        if math.isinf(cap):
            # We'll defer inf to a large number later
            pass
        net.add_edge(u, v, 0.0 if math.isinf(cap) else cap)
        delta[u] -= lo
        delta[v] += lo

    # Build a bound for "infinite" capacities = sum supplies + sum finite highs + sum lows + 1
    total_supply = sum(float(s) for s in sources.values())
    sum_finite_caps = 0.0
    for (_, lo, hi, _) in edge_list:
        if not math.isinf(hi):
            sum_finite_caps += hi
    INF_CAP = max(total_supply + sum_finite_caps + 1.0, 1e6)

    # Fix infinite capacity edges to INF_CAP in the underlying net
    for (u,v), lo, hi, _ in edge_list:
        if math.isinf(hi):
            # update capacity
            net.add_edge(u, v, INF_CAP)  # previously added 0, so this sets capacity to INF_CAP

    # 3) Feasibility for lower bounds (ignoring supplies first)
    SS = "__LB_SUPERSOURCE__"
    TT = "__LB_SUPERSINK__"
    for v in set(list(delta.keys()) + list(nodes)):
        if delta[v] > TOL:
            net.add_edge(SS, v, delta[v])
        elif delta[v] < -TOL:
            net.add_edge(v, TT, -delta[v])
    # Run max flow on lower-bounds feasibility network
    max1, visited1 = net.max_flow(SS, TT)
    required = sum(delta[v] for v in delta if delta[v] > TOL)
    if max1 + 1e-8 < required:
        # Infeasible lower bounds; produce certificate
        reachable = sorted([n for n in visited1 if n != SS and not n.startswith("__")], key=str)
        deficit = required - max1
        # Identify tight edges crossing the cut
        tight_edges = []
        for (u,v), cap in list(net.cap.items()):
            if u == SS or v == TT or u == TT or v == SS:
                continue
            if (u in visited1) and (v not in visited1):
                if net.residual(u, v) <= TOL:
                    tight_edges.append({"from": u, "to": v, "flow_needed": deficit})
        out = {
            "status": "infeasible",
            "cut_reachable": reachable,
            "deficit": {
                "demand_balance": deficit,
                "tight_nodes": [],
                "tight_edges": sorted(tight_edges, key=lambda e: (str(e["from"]), str(e["to"])))
            }
        }
        print(json.dumps(out, sort_keys=True, separators=(",", ":")))
        return

    # Extract the flows used so far on original edges (net.flow is for transformed capacities). This corresponds to f_lb on (u,v).
    f_lb = defaultdict(float)
    for (u,v), _, hi, _ in edge_list:
        if (u,v) in net.flow:
            f_lb[(u,v)] = net.flow[(u,v)]
        else:
            f_lb[(u,v)] = 0.0

    # 4) Main flow: route supplies to sink on residual capacities
    # Build residual network
    res = FlowNet()
    # Add all nodes
    for (u,v), lo, hi, meta in edge_list:
        # forward residual capacity
        cap_fwd = (INF_CAP if math.isinf(hi) else hi - lo) - f_lb[(u,v)]
        if cap_fwd < 0: cap_fwd = 0.0
        res.add_edge(u, v, cap_fwd)
        # backward residual capacity
        cap_bwd = f_lb[(u,v)]
        if cap_bwd < 0: cap_bwd = 0.0
        res.add_edge(v, u, cap_bwd)

    # Super source S0 connects to each real source with capacity = supply (fixed supplies)
    S0 = "__MAIN_SUPERSOURCE__"
    T0 = "__MAIN_SUPERSINK__"
    total_supply = 0.0
    for s, amt in sorted(sources.items(), key=lambda kv: str(kv[0])):
        total_supply += float(amt)
        s_node = out_node.get(s, s)
        res.add_edge(S0, s_node, float(amt))
    # Connect sink to T0
    sink_node = in_node.get(sink, sink)
    res.add_edge(sink_node, T0, total_supply)

    max2, visited2 = res.max_flow(S0, T0)
    if max2 + 1e-8 < total_supply:
        # Build cut certificate
        reachable = sorted([n for n in visited2 if n not in (S0, T0)], key=str)
        deficit = total_supply - max2
        tight_edges = []
        for (u,v), cap in list(res.cap.items()):
            if u == S0 or v == T0 or u == T0 or v == S0:
                continue
            if (u in visited2) and (v not in visited2):
                if res.residual(u, v) <= TOL:
                    tight_edges.append({"from": u, "to": v, "flow_needed": deficit})
        # Tight nodes: internal split edges (vin->vout) saturated
        tight_nodes = []
        for ((u,v), lo, hi, meta) in edge_list:
            if meta.get("_internal") and meta.get("_node") and (u in visited2) and (v not in visited2):
                if res.residual(u, v) <= TOL:
                    tight_nodes.append(meta["_node"])
        out = {
            "status": "infeasible",
            "cut_reachable": reachable,
            "deficit": {
                "demand_balance": deficit,
                "tight_nodes": sorted(sorted(set(tight_nodes), key=str)),
                "tight_edges": sorted(tight_edges, key=lambda e: (str(e["from"]), str(e["to"])))
            }
        }
        print(json.dumps(out, sort_keys=True, separators=(",", ":")))
        return

    # Reconstruct final flows on original edges: f = lo + f_lb + f_path (forward) - f_path(reverse)
    # To get f_path, we need the final residual flow additions we pushed in 'res' starting from zeros.
    # In 'res', flow[(u,v)] is the added flow on residual edge (u->v) with capacities cap_fwd/cap_bwd.
    f_add = defaultdict(float)
    for (u,v), lo, hi, meta in edge_list:
        # Forward residual edge (u->v) carries flow additions
        add_fwd = res.flow.get((u, v), 0.0)
        # Reverse residual edge contributes negative additions
        add_rev = res.flow.get((v, u), 0.0)
        f_add[(u, v)] = add_fwd - add_rev

    final_flows = []
    total_to_sink = 0.0
    for (u,v), lo, hi, meta in edge_list:
        f = lo + f_lb[(u,v)] + f_add[(u,v)]
        # Clamp small negatives to 0, small overshoots to hi
        if f < 0 and f > -1e-9:
            f = 0.0
        if not math.isinf(hi) and f > hi + 1e-9:
            f = hi
        # Exclude internal node-split edges from reported flows? The schema example shows only original edges.
        if meta.get("_internal"):
            # internal edge for node capacity; we don't report it as a belt flow (only edges listed by user are reported)
            pass
        else:
            final_flows.append({"from": meta["from"], "to": meta["to"], "flow": f})
        if v == sink_node:
            total_to_sink += f

    out = {
        "status": "ok",
        "max_flow_per_min": total_to_sink,
        "flows": final_flows
    }
    print(json.dumps(out, sort_keys=True, separators=(",", ":")))

def main():
    data = read_input()
    solve_belts(data)

if __name__ == "__main__":
    main()
