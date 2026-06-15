import json
from collections import deque
from flask import Flask, request, jsonify
from flask_cors import CORS
from collections import defaultdict, deque

app = Flask(__name__)
CORS(app)

# Load network data
try:
    with open('data.json', 'r') as f:
        network_data = json.load(f)
except Exception:
    network_data = {"nodes": [], "edges": []}


# ─── Helper: build graph ──────────────────────────────────────────────────────
def build_graph():
    graph = {}
    edge_amounts = {}
    node_assets = {}
    for n in network_data['nodes']:
        graph[n['id']] = []
        node_assets[n['id']] = n['assets']
    for e in network_data['edges']:
        graph[e['source']].append(e['target'])
        edge_amounts[(e['source'], e['target'])] = e['amount']
    return graph, edge_amounts, node_assets


# ─── Fix 1: Cascade ───────────────────────────────────────────────────────────
# Frontend sends: {"start_node": "IL&FS", "threshold": 0.1}
# Frontend expects back: {"steps": [["IL&FS"], ["DHFL", "Indiabulls"]]}
# Steps = wave by wave array of arrays
@app.route('/api/cascade', methods=['POST'])
def cascade():
    data = request.get_json() or {}
    
    # Accept both "start_node" (frontend) and "node" (old format)
    node = data.get('start_node') or data.get('node')
    threshold_pct = data.get('threshold', 0.1)
    
    if not node:
        return jsonify({"error": "start_node parameter is required."}), 400

    graph, edge_amounts, node_assets = build_graph()

    # BFS wave by wave
    visited = set([node])
    defaulted = set([node])
    waves = [[node]]
    frontier = [node]

    while frontier:
        next_wave = []
        for current in frontier:
            for neighbor in graph.get(current, []):
                if neighbor not in defaulted:
                    total_exposure = sum(
                        edge_amounts.get((d, neighbor), 0)
                        for d in defaulted
                    )
                    threshold = node_assets.get(neighbor, 10000) * threshold_pct
                    if total_exposure > threshold:
                        defaulted.add(neighbor)
                        next_wave.append(neighbor)
        if next_wave:
            waves.append(next_wave)
        frontier = next_wave

    # Also return flat cascade_order for reference
    cascade_order = []
    for wave_idx, wave in enumerate(waves[1:], 1):
        for entity in wave:
            cascade_order.append({
                "entity": entity,
                "wave": wave_idx
            })

    return jsonify({
        "steps": waves,           # what frontend needs
        "cascade_order": cascade_order,
        "total_affected": len(defaulted) - 1,
        "start_node": node
    })


# ─── Fix 2: SCC ───────────────────────────────────────────────────────────────
# Frontend calls GET /api/scc (no body)
# Frontend expects: {"clusters": [["SBI", "PNB"], ["IL&FS", "DHFL"]]}
@app.route('/api/scc', methods=['GET', 'POST'])
def scc():
    graph, _, _ = build_graph()

    # Tarjan's SCC
    index_counter = [0]
    stack = []
    lowlinks = {}
    index = {}
    on_stack = {}
    sccs = []

    def strongconnect(node):
        index[node] = index_counter[0]
        lowlinks[node] = index_counter[0]
        index_counter[0] += 1
        stack.append(node)
        on_stack[node] = True

        for neighbor in graph.get(node, []):
            if neighbor not in index:
                strongconnect(neighbor)
                lowlinks[node] = min(lowlinks[node], lowlinks[neighbor])
            elif on_stack.get(neighbor):
                lowlinks[node] = min(lowlinks[node], index[neighbor])

        if lowlinks[node] == index[node]:
            scc_group = []
            while True:
                w = stack.pop()
                on_stack[w] = False
                scc_group.append(w)
                if w == node:
                    break
            sccs.append(scc_group)

    for node in graph:
        if node not in index:
            strongconnect(node)

    dangerous = [s for s in sccs if len(s) > 1]

    return jsonify({
        "clusters": sccs,              # what frontend expects
        "dangerous_clusters": dangerous,
        "total_dangerous": len(dangerous)
    })


# ─── Fix 3 + 4: Bailout ───────────────────────────────────────────────────────
# Frontend calls /api/knapsack not /api/bailout
# Frontend expects: {"bailout_nodes": [...], "total_cost": ..., "total_value": ...}
@app.route('/api/knapsack', methods=['POST'])
@app.route('/api/bailout', methods=['POST'])
def bailout():
    data = request.get_json() or {}
    budget = data.get('budget')
    if budget is None:
        return jsonify({"error": "Budget parameter is required."}), 400

    try:
        budget = int(float(budget))
    except ValueError:
        return jsonify({"error": "Budget must be numeric."}), 400

    entities = network_data['nodes']
    n = len(entities)
    scaled_budget = budget // 1000

    costs = [max(1, int(e['assets'] * 0.2) // 1000) for e in entities]
    values = [e['assets'] for e in entities]
    names = [e['id'] for e in entities]

    # DP table
    dp = [[0] * (scaled_budget + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        for w in range(scaled_budget + 1):
            if costs[i-1] <= w:
                dp[i][w] = max(
                    dp[i-1][w],
                    dp[i-1][w - costs[i-1]] + values[i-1]
                )
            else:
                dp[i][w] = dp[i-1][w]

    # Traceback
    saved_entities = []
    bailout_nodes = []
    w = scaled_budget
    total_cost = 0
    total_value = 0

    for i in range(n, 0, -1):
        if dp[i][w] != dp[i-1][w]:
            bailout_nodes.append(names[i-1])
            saved_entities.append({
                "entity": names[i-1],
                "bailout_cost": costs[i-1] * 1000,
                "assets_saved": values[i-1]
            })
            total_cost += costs[i-1] * 1000
            total_value += values[i-1]
            w -= costs[i-1]

    return jsonify({
        "bailout_nodes": bailout_nodes,    # what frontend expects
        "saved_entities": saved_entities,
        "total_cost": total_cost,
        "total_value": total_value,        # frontend shows this
        "total_assets_saved": total_value,
        "budget": budget
    })


def bfs_find_path(graph, source, sink, parent):
    visited = set([source])
    queue = deque([source])
    while queue:
        node = queue.popleft()
        for neighbor in graph[node]:
            if neighbor not in visited and graph[node][neighbor] > 0:
                visited.add(neighbor)
                parent[neighbor] = node
                if neighbor == sink:
                    return True
                queue.append(neighbor)
    return False

@app.route('/api/mincut', methods=['POST'])
def mincut():
    data = request.get_json() or {}
    source = data.get('source')
    sink = data.get('sink')

    if not source or not sink:
        return jsonify({"error": "source and sink required"}), 400

    # Build capacity graph
    graph = defaultdict(lambda: defaultdict(int))
    for e in network_data['edges']:
        graph[e['source']][e['target']] += e['amount']

    # Ford-Fulkerson using BFS (Edmonds-Karp)
    max_flow = 0
    flow_steps = []

    while True:
        parent = {}
        if not bfs_find_path(graph, source, sink, parent):
            break

        # Find bottleneck
        path_flow = float('inf')
        path = []
        node = sink
        while node != source:
            prev = parent[node]
            path_flow = min(path_flow, graph[prev][node])
            path.append((prev, node))
            node = prev
        path.reverse()

        # Update capacities
        node = sink
        while node != source:
            prev = parent[node]
            graph[prev][node] -= path_flow
            graph[node][prev] += path_flow
            node = prev

        max_flow += path_flow
        flow_steps.append({
            "path": [f"{p[0]} → {p[1]}" for p in path],
            "flow": path_flow
        })

    # Find min cut using BFS on residual graph
    visited = set()
    queue = deque([source])
    visited.add(source)
    while queue:
        node = queue.popleft()
        for neighbor in graph[node]:
            if neighbor not in visited and graph[node][neighbor] > 0:
                visited.add(neighbor)
                queue.append(neighbor)

    # Cut edges = edges from visited to unvisited
    cut_edges = []
    for e in network_data['edges']:
        if e['source'] in visited and e['target'] not in visited:
            cut_edges.append({
                "source": e['source'],
                "target": e['target'],
                "amount": e['amount'],
                "interpretation": f"Freeze loan from {e['source']} to {e['target']} (₹{e['amount']} Cr)"
            })

    return jsonify({
        "source": source,
        "sink": sink,
        "max_flow": max_flow,
        "flow_steps": flow_steps,
        "cut_edges": cut_edges,
        "total_cut_amount": sum(e['amount'] for e in cut_edges),
        "interpretation": f"Freezing {len(cut_edges)} financial relationships blocks ₹{max_flow} Cr of contagion flow"
    })
    
@app.route('/api/greedy_bailout', methods=['POST'])
def greedy_bailout():
    data = request.get_json() or {}
    budget = data.get('budget')
    if budget is None:
        return jsonify({"error": "Budget parameter is required."}), 400

    try:
        budget = int(float(budget))
    except ValueError:
        return jsonify({"error": "Budget must be numeric."}), 400

    entities = network_data['nodes']
    costs = [max(1000, int(e['assets'] * 0.2)) for e in entities]
    values = [e['assets'] for e in entities]
    names = [e['id'] for e in entities]

    # Greedy by value/cost ratio — highest bang per buck first
    items = sorted(
        zip(names, costs, values),
        key=lambda x: x[2] / x[1],
        reverse=True
    )

    greedy_saved = []
    greedy_nodes = []
    remaining = budget
    total_cost = 0
    total_value = 0

    for name, cost, value in items:
        if cost <= remaining:
            greedy_nodes.append(name)
            greedy_saved.append({
                "entity": name,
                "bailout_cost": cost,
                "assets_saved": value
            })
            remaining -= cost
            total_cost += cost
            total_value += value

    return jsonify({
        "bailout_nodes": greedy_nodes,
        "saved_entities": greedy_saved,
        "total_cost": total_cost,
        "total_assets_saved": total_value,
        "budget": budget,
        "approach": "greedy"
    })
    
@app.route('/api/historical', methods=['GET'])
def historical():
    scenarios = [
        {
            "id": "ilfs_2018",
            "name": "IL&FS Crisis 2018",
            "year": 2018,
            "trigger_node": "IL&FS",
            "description": "IL&FS defaulted on ₹91,000 Cr of debt, freezing India's entire NBFC sector overnight",
            "actual_impact": "₹91,000 Cr frozen, credit markets seized for months",
            "color": "#dc2626"
        },
        {
            "id": "yesbank_2020",
            "name": "Yes Bank Crisis 2020",
            "year": 2020,
            "trigger_node": "Yes Bank",
            "description": "Yes Bank collapsed due to bad loans, RBI had to emergency intervene at midnight",
            "actual_impact": "RBI imposed moratorium, SBI led ₹10,000 Cr rescue package",
            "color": "#ea580c"
        },
        {
            "id": "pnb_fraud_2018",
            "name": "PNB Fraud 2018",
            "year": 2018,
            "trigger_node": "PNB",
            "description": "₹13,500 Cr fraud by Nirav Modi exposed, PNB stock crashed 30% in one day",
            "actual_impact": "Triggered tighter banking regulations across all PSU banks",
            "color": "#ca8a04"
        }
    ]
    return jsonify({"scenarios": scenarios})

import os

if __name__ == '__main__':
    app.run(
        host='0.0.0.0',
        port=int(os.environ.get('PORT', 5000))
    )