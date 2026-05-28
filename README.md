# DAA Backend API

A Flask backend API for network analysis, cascade propagation, strongly connected components, and bailout optimization.

## Requirements

Install dependencies from `requirements.txt`:
```bash
pip install -r requirements.txt
```

## Running the Server

Start the development server:
```bash
python app.py
```

The server runs on `http://127.0.0.1:5000` by default.

## API Endpoints

### 1. POST `/api/cascade`
Calculates cascade propagation order starting from a specific node.
* **Payload**: `{"node": "<node_id>"}`
* **Response**: `{"node": "<node_id>", "cascade_order": []}`

### 2. POST `/api/scc`
Retrieves strongly connected components within the network.
* **Payload**: `{}`
* **Response**: `{"scc": []}`

### 3. POST `/api/bailout`
Calculates optimal entities to save given a specific budget constraints.
* **Payload**: `{"budget": 10000}`
* **Response**: `{"budget": 10000, "saved_entities": []}`
