"""Print each span/log attribute: key, length, and which call markers it holds.
usage: python3 inspect_dump.py <route> <dump.json>..."""
import json
import sys

route = sys.argv[1]
MARKS = [f"{p}{route}_{i}" for i in range(3) for p in ("tool_", "BEGIN_", "END_")]


def show(prefix, attrs):
    for k, v in attrs.items():
        sv = v if isinstance(v, str) else json.dumps(v)
        hit = [m.replace(route + "_", "") for m in MARKS if m in sv]
        if hit or "message" in k or "tool" in k:
            print(f"  {prefix}{k} len={len(sv)} {' '.join(hit)}")


for path in sys.argv[2:]:
    d = json.load(open(path))
    print("==", path.split("/")[-1])
    for s in d["spans"]:
        show("span.", s["attributes"])
        for e in s["events"]:
            show(f"event[{e['name']}].", e["attributes"])
    for l in d["logs"]:
        show(f"log[{l['event_name']}].", l["attributes"])
