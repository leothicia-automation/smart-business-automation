import json
import time
from urllib.request import Request, urlopen

BASE_URL = "http://127.0.0.1:8000"

def post_json(path: str, payload: dict) -> tuple[int, dict, float]:
    data = json.dumps(payload).encode("utf-8")
    req = Request(
        f"{BASE_URL}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    with urlopen(req, timeout=15) as resp:
        body = json.loads(resp.read().decode("utf-8"))
        return resp.status, body, round((time.perf_counter() - t0) * 1000, 1)

def get_json(path: str) -> tuple[int, dict]:
    with urlopen(f"{BASE_URL}{path}", timeout=10) as resp:
        return resp.status, json.loads(resp.read().decode("utf-8"))

checks = []

code, health = get_json("/copilot/health")
checks.append(("GET /copilot/health", code == 200 and "provider" in health, f"status={code}, provider={health.get('provider')}"))

code, ctx = get_json("/copilot/context?limit=15")
checks.append(("GET /copilot/context", code == 200 and "leads" in ctx and "summary" in ctx, f"status={code}, leads={len(ctx.get('leads', []))}"))

code, res, ms = post_json("/copilot/chat", {
    "question": "Quels sont mes 5 meilleurs prospects et quelle est la valeur de mon pipeline ?",
    "kind": "chat",
    "limit": 15,
})
checks.append(("Route SQLite déterministe (Top 5)", code == 200 and res.get("provider") == "sqlite" and ms < 2000, f"provider={res.get('provider')}, latency={ms}ms"))
checks.append(("Format réponse SQLite vérifiée", bool(res.get("answer")) and "Synthèse SQLite" in res.get("answer", ""), "OK" if "Synthèse SQLite" in res.get("answer", "") else "Texte inattendu"))

passed = sum(1 for _, ok, _ in checks if ok)
print(f"\n=== RÉSULTAT EVAL COPILOT : {passed}/{len(checks)} ===")
for name, ok, detail in checks:
    print(f"[{'PASS' if ok else 'FAIL'}] {name} -> {detail}")
