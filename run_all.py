"""Start the mock, run every stack x setting in its own process, write
out/results.jsonl and results.csv. Run with the system python3 inside WSL,
from the repo root after setup.sh (venv_v2, venv_v2_repro, venv_oi, venv_tl, venv_gn next to this file)."""
import csv
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 18080
OUT = os.path.join(HERE, "out")
os.makedirs(OUT, exist_ok=True)
open(os.path.join(OUT, "mock_log.jsonl"), "w").close()

VENV = {"v2_nohttpx": "venv_v2_repro"}
PKG = {"v2_nohttpx": "opentelemetry-instrumentation-openai-v2",
       "v2": "opentelemetry-instrumentation-openai-v2",
       "oi": "openinference-instrumentation-openai",
       "tl": "opentelemetry-instrumentation-openai",
       "gn": "opentelemetry-instrumentation-genai-openai"}
LABEL = {"v2_nohttpx": "opentelemetry-instrumentation-openai-v2 [plain install: util-genai 1.3b0, no httpx]",
         "v2": "opentelemetry-instrumentation-openai-v2 [util-genai pinned 1.1b0 + httpx 0.29.0]"}
LIMIT = {"OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT": "4096"}
SETTINGS = {
    "v2_nohttpx": {
        "capture": {"OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "true"},
    },
    "v2": {
        "default": {},
        "capture": {"OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "true"},
        "capture_latest_span_and_event": {
            "OTEL_SEMCONV_STABILITY_OPT_IN": "gen_ai_latest_experimental",
            "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "SPAN_AND_EVENT"},
        "capture_limit4096": {"OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "true", **LIMIT},
        "capture_latest_limit4096": {
            "OTEL_SEMCONV_STABILITY_OPT_IN": "gen_ai_latest_experimental",
            "OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "SPAN_AND_EVENT", **LIMIT},
    },
    "oi": {
        "default": {},
        "capture": {"OPENINFERENCE_HIDE_INPUTS": "false", "OPENINFERENCE_HIDE_OUTPUTS": "false",
                    "OPENINFERENCE_HIDE_OUTPUT_MESSAGES": "false"},
        "capture_limit4096": {"OPENINFERENCE_HIDE_INPUTS": "false", "OPENINFERENCE_HIDE_OUTPUTS": "false",
                              **LIMIT},
    },
    "gn": {
        "default": {},
        "capture": {"OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "true"},
        "capture_span_only": {"OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "span_only"},
        "capture_span_and_event": {"OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "span_and_event"},
        "capture_span_only_limit4096": {"OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "span_only", **LIMIT},
        "capture_span_and_event_limit4096": {"OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT": "span_and_event", **LIMIT},
    },
    "tl": {
        "default": {},
        "capture": {"TRACELOOP_TRACE_CONTENT": "true"},
        "capture_limit4096": {"TRACELOOP_TRACE_CONTENT": "true", **LIMIT},
    },
}


def versions(py):
    code = ("import importlib.metadata as m,json;"
            "print(json.dumps({p:m.version(p) for p in ['openai','opentelemetry-sdk',%r] + (['httpx'] if __import__('importlib.util').util.find_spec('httpx') else [])}))")
    out = {}
    for s, p in PKG.items():
        r = subprocess.run([os.path.join(HERE, VENV.get(s, f"venv_{s}"), "bin/python"), "-c", code % p],
                           capture_output=True, text=True)
        out[s] = json.loads(r.stdout)
    return out


ONLY = sys.argv[1:]  # e.g. `python3 run_all.py gn` reruns one stack and keeps the other rows
if ONLY:
    SETTINGS = {k: v for k, v in SETTINGS.items() if k in ONLY}
    PKG = {k: v for k, v in PKG.items() if k in ONLY}

srv = subprocess.Popen([sys.executable, os.path.join(HERE, "mock_server.py"), str(PORT)])
time.sleep(1.0)
rows, raw = [], []
try:
    vers = versions(sys.executable)
    vpath = os.path.join(OUT, "versions.json")
    if ONLY and os.path.exists(vpath):
        vers = {**json.load(open(vpath)), **vers}
    json.dump(vers, open(vpath, "w"), indent=1)
    for stack, sets in SETTINGS.items():
        for setting, env in sets.items():
            e = {k: v for k, v in os.environ.items()
                 if not k.startswith(("OTEL_", "OPENINFERENCE_", "TRACELOOP_"))}
            e.update(env)
            e["OTEL_PYTHON_DISABLED_INSTRUMENTATIONS"] = ""
            r = subprocess.run([os.path.join(HERE, VENV.get(stack, f"venv_{stack}"), "bin/python"),
                                os.path.join(HERE, "harness.py"), stack.split("_")[0], setting, str(PORT),
                                os.path.join(OUT, "dumps")],
                               env=e, capture_output=True, text=True, timeout=300)
            if r.returncode:
                print(stack, setting, "FAILED\n", r.stderr[-3000:])
            for line in r.stdout.splitlines():
                if not line.startswith("{"):
                    continue
                d = json.loads(line)
                d["version"] = vers[stack][PKG[stack]]
                d["env"] = env
                raw.append(d)
                calls = d["calls"]
                seen = sum(1 for c in calls if c["name_seen"] and c["args"] == "complete")
                sts = sorted({c["args"] for c in calls})
                so = d["calls_spans_only"]
                seen_so = sum(1 for c in so if c["name_seen"] and c["args"] == "complete")
                notes = []
                if d["n_spans"] == 0:
                    notes.append("NO SPAN")
                else:
                    notes.append(f"spans={d['n_spans']}:{'|'.join(sorted(set(d['span_names'])))}")
                notes.append(f"logs={d['n_logs']}")
                if d["n_logs"]:
                    notes.append(f"spans_only_seen={seen_so}/{len(so)}({'/'.join(sorted({c['args'] for c in so}))})")
                if d.get("instrument_error"):
                    notes.append("instrumentor_import_failed=" + d["instrument_error"])
                if d["error"]:
                    notes.append("client_error=" + d["error"])
                if not d["client_got_all"]:
                    notes.append("client_did_not_reassemble_all")
                ns = sum(c["name_seen"] for c in calls)
                if ns != len(calls):
                    notes.append(f"names_seen={ns}/{len(calls)}")
                if "truncated" in sts:
                    notes.append("max_arg_string=" + str(max(c["longest_arg_string"] for c in calls))
                                 + f"/{calls[0]['args_len']}")
                locs = sorted({l.split(".attr")[0].split(".event")[0] + (".attr" if ".attr" in l else ".event" if ".event" in l else "")
                               for c in calls for l in c["arg_locs"]})
                if locs:
                    notes.append("where=" + ";".join(locs)[:200])
                rows.append({"stack": LABEL.get(stack, PKG[stack]), "version": d["version"], "route": d["route"],
                             "setting": setting, "calls_returned": len(calls), "calls_seen": seen,
                             "args_status": "/".join(sts), "notes": " ".join(notes)})
                print(f"{stack:3} {setting:32} {d['route']:24} {seen}/{len(calls)} {'/'.join(sts):20} {' '.join(notes)[:120]}")
finally:
    srv.terminate()

if ONLY:
    keep = [json.loads(l) for l in open(os.path.join(OUT, "results.jsonl")) if json.loads(l)["stack"] not in ONLY]
    raw = keep + raw
    old = [r for r in csv.DictReader(open(os.path.join(HERE, "results.csv")))
           if r["stack"] not in {LABEL.get(k, PKG[k]) for k in ONLY}]
    rows = old + rows
with open(os.path.join(OUT, "results.jsonl"), "w") as f:
    for d in raw:
        f.write(json.dumps(d) + "\n")
with open(os.path.join(HERE, "results.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["stack", "version", "route", "setting", "calls_returned",
                                      "calls_seen", "args_status", "notes"])
    w.writeheader()
    w.writerows(rows)
