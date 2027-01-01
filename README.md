# SmartLead AI Pro

Plateforme AI Sales Intelligence & Automation (FastAPI, SQLite WAL, Copilot hybride Ollama + routage SQLite deterministe, UI vanilla JS/CSS).

## Architecture
- Backend (app/main.py, app/copilot.py) : API CRM, persistance SQLite en mode WAL, historique isole par request_id, telemetrie (provider, latency_ms).
- Routage hybride anti-hallucination : requetes KPI / Top prospects routees vers SQLite (provider: "sqlite"), redaction d'emails et analyses deleguees a Ollama (llama3.2:latest).
- Frontend (static/index.html, static/copilot.js, static/copilot-design.js) : KPI cards, Kanban, cartes prospects, etats persistants des actions (is-loading, is-done, is-asked) et rendu securise.

## Demarrage rapide
    .\.venv\Scripts\python.exe seed_5_leads.py
    .\.venv\Scripts\uvicorn.exe app.main:app --reload

## Verification & Evaluation
    node --check static\copilot.js
    node --check static\copilot-design.js
    .\.venv\Scripts\python.exe -m py_compile app\copilot.py
    .\.venv\Scripts\python.exe tests\eval_copilot.py

Dernier benchmark local : 4/4 PASS (route SQLite Top 5 a 26.5 ms).
