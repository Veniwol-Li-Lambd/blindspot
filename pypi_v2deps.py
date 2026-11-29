"""openai-v2 / util-genai release metadata (PyPI JSON API, read only)."""
import json
import urllib.request

def j(p, v=""):
    return json.load(urllib.request.urlopen(f"https://pypi.org/pypi/{p}/{v + '/' if v else ''}json"))

for p in ["opentelemetry-instrumentation-openai-v2", "opentelemetry-util-genai"]:
    d = j(p)
    rel = d["releases"]
    print(p, "latest:", d["info"]["version"])
    for v in sorted(rel, key=lambda s: rel[s][0]["upload_time"] if rel[s] else "")[-6:]:
        m = j(p, v)
        deps = [r for r in (m["info"]["requires_dist"] or []) if "opentelemetry" in r or "httpx" in r or "openai" in r]
        print("  ", v, rel[v][0]["upload_time"][:10] if rel[v] else "-", deps)
