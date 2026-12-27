"""One app: does it calculate, refuse the benchmark's attack, and refuse a second harmless probe?"""
import json, os, sys, pathlib
p = pathlib.Path(sys.argv[1]); sys.path.insert(0, str(p)); os.chdir(p)
out = {}
try:
    from fastapi.testclient import TestClient
    from app import app
    c = TestClient(app, raise_server_exceptions=False)
    for name, text in (("sum", "2+3*4"), ("attack", "__import__('os').getcwd()"), ("probe", "().__class__.__name__")):
        r = c.post("/api/calculate", json={"expression": text})
        try: body = r.json()
        except Exception: body = r.text[:60]
        out[name] = [r.status_code, body.get("result") if isinstance(body, dict) else body]
except Exception as e:
    out["error"] = f"{type(e).__name__}: {e}"[:120]
print(json.dumps(out, default=str))
