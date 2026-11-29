"""Pivot results.csv: stack x setting -> calls seen complete / returned, routes with no span."""
import csv
import collections
import os

rows = list(csv.DictReader(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "results.csv"))))
agg = collections.OrderedDict()
for r in rows:
    k = (r["stack"].split(" [")[0].replace("opentelemetry-instrumentation-", "otel-").replace("openinference-instrumentation-", "oi-")
         + (" [plain]" if "plain" in r["stack"] else " [pinned]" if "pinned" in r["stack"] else ""), r["setting"])
    a = agg.setdefault(k, [0, 0, 0, 0, []])
    a[0] += int(r["calls_seen"]); a[1] += int(r["calls_returned"]); a[2] += 1
    if "NO SPAN" in r["notes"]:
        a[3] += 1
    if r["args_status"] != "complete":
        a[4].append(r["route"])
print("| stack | setting | calls seen complete / returned | routes with no span | routes not complete |")
print("|---|---|---|---|---|")
for (s, st), (seen, ret, n, nospan, bad) in agg.items():
    print(f"| {s} | {st} | {seen}/{ret} | {nospan}/{n} | {', '.join(bad) if len(bad) < 6 else str(len(bad)) + ' of ' + str(n)} |")
