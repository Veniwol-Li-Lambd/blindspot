"""Which openai releases depend on httpx vs httpx2 (PyPI JSON API, read only)."""
import json
import urllib.request

def meta(v):
    d = json.load(urllib.request.urlopen(f"https://pypi.org/pypi/openai/{v}/json"))
    deps = [r for r in (d["info"]["requires_dist"] or []) if r.startswith("httpx")]
    return deps, d["urls"][0]["upload_time"][:10]

allv = json.load(urllib.request.urlopen("https://pypi.org/pypi/openai/json"))["releases"]
for v in ["2.54.0", "3.0.0", "3.30.0", "3.45.0", "3.50.0", "3.55.0", "3.57.0", "3.58.0", "3.59.0", "3.60.0"]:
    if v in allv:
        print(v, *meta(v))
