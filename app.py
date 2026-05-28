import json
from flask import Flask, request, jsonify
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# Load network data
try:
    with open('data.json', 'r') as f:
        network_data = json.load(f)
except Exception:
    network_data = {"nodes": [], "edges": []}

@app.route('/api/cascade', methods=['POST'])
def cascade():
    data = request.get_json() or {}
    node = data.get('node')
    if not node:
        return jsonify({"error": "Node parameter is required."}), 400

    # Build adjacency list with edge amounts
    graph = {}
    edge_amounts = {}
    for n in network_data['nodes']:
        graph[n['id']] = []
    for e in network_data['edges']:
        graph[e['source']].append(e['target'])
        edge_amounts[(e['source'], e['target'])] = e['amount']

    # Get node assets for threshold calculation
    node_assets = {}
    for n in network_data['nodes']:
        node_assets[n['id']] = n['assets']

    # BFS cascade propagation
    visited = set()
    queue = [node]
    cascade_order = []
    defaulted = set([node])
    
    while queue:
        current = queue.pop(0)
        if current in visited:
            continue
        visited.add(current)
        
        # Check each neighbor
        for neighbor in graph.get(current, []):
            if neighbor not in defaulted:
                # Calculate total exposure from all defaulted nodes
                total_exposure = sum(
                    edge_amounts.get((d, neighbor), 0)
                    for d in defaulted
                )
                # Threshold: if exposure > 10% of assets, neighbor defaults
                threshold = node_assets.get(neighbor, 10000) * 0.1
                if total_exposure > threshold:
                    defaulted.add(neighbor)
                    queue.append(neighbor)
                    cascade_order.append({
                        "entity": neighbor,
                        "defaulted_because_of": current,
                        "exposure": total_exposure,
                        "threshold": threshold
                    })

    return jsonify({
        "node": node,
        "cascade_order": cascade_order,
        "total_affected": len(cascade_order)
    })

@app.route('/api/scc', methods=['POST'])
def scc():
    # Build adjacency list
    graph = {}
    for n in network_data['nodes']:
        graph[n['id']] = []
    for e in network_data['edges']:
        graph[e['source']].append(e['target'])

    # Tarjan's SCC algorithm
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

    # Only return SCCs with more than 1 node — these are dangerous clusters
    dangerous = [s for s in sccs if len(s) > 1]
    all_sccs = sccs

    return jsonify({
        "all_sccs": all_sccs,
        "dangerous_clusters": dangerous,
        "total_dangerous": len(dangerous)
    })
    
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

    # Each entity has a bailout cost and a value (assets worth saving)
    entities = network_data['nodes']
    n = len(entities)
    
    # Scale down for DP table — divide by 1000
    scaled_budget = budget // 1000
    
    # Bailout cost = 20% of assets, value = full assets
    costs = [max(1, int(e['assets'] * 0.2) // 1000) for e in entities]
    values = [e['assets'] for e in entities]
    names = [e['id'] for e in entities]

    # Build DP table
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

    # Traceback to find which entities were selected
    saved = []
    w = scaled_budget
    for i in range(n, 0, -1):
        if dp[i][w] != dp[i-1][w]:
            saved.append({
                "entity": names[i-1],
                "bailout_cost": costs[i-1] * 1000,
                "assets_saved": values[i-1]
            })
            w -= costs[i-1]

    total_assets_saved = sum(s['assets_saved'] for s in saved)
    total_cost = sum(s['bailout_cost'] for s in saved)

    return jsonify({
        "budget": budget,
        "saved_entities": saved,
        "total_assets_saved": total_assets_saved,
        "total_cost": total_cost
    })

if __name__ == '__main__':
    app.run(debug=True, port=5000)
