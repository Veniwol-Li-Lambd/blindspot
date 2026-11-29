"""Run every route through one instrumentation stack in this process and
check the exported spans / span events / log records against ground truth.

usage: python harness.py <stack:v2|oi|tl> <setting> <port> <outdir>
Env vars for the setting are set by run_all.py before this process starts.
Prints one JSON line per route.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scenarios import ROUTES, calls_for  # noqa: E402

stack, setting, port, outdir = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]

from opentelemetry import trace, _logs  # noqa: E402
from opentelemetry.sdk.trace import TracerProvider  # noqa: E402
from opentelemetry.sdk.trace.export import SimpleSpanProcessor  # noqa: E402
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter  # noqa: E402
from opentelemetry.sdk._logs import LoggerProvider  # noqa: E402
from opentelemetry.sdk._logs.export import SimpleLogRecordProcessor  # noqa: E402
try:
    from opentelemetry.sdk._logs.export import InMemoryLogRecordExporter as _MemLog
except ImportError:
    from opentelemetry.sdk._logs.export import InMemoryLogExporter as _MemLog

span_exp = InMemorySpanExporter()
tp = TracerProvider()
tp.add_span_processor(SimpleSpanProcessor(span_exp))
trace.set_tracer_provider(tp)
log_exp = _MemLog()
lp = LoggerProvider()
lp.add_log_record_processor(SimpleLogRecordProcessor(log_exp))
_logs.set_logger_provider(lp)
try:
    from opentelemetry import _events
    from opentelemetry.sdk._events import EventLoggerProvider
    _events.set_event_logger_provider(EventLoggerProvider(lp))
except Exception:
    pass

INSTRUMENT_ERROR = None
try:
    if stack == "v2":
        from opentelemetry.instrumentation.openai_v2 import OpenAIInstrumentor
    elif stack == "oi":
        from openinference.instrumentation.openai import OpenAIInstrumentor
    elif stack == "tl":
        from opentelemetry.instrumentation.openai import OpenAIInstrumentor
    elif stack == "gn":
        from opentelemetry.instrumentation.genai.openai import OpenAIInstrumentor
    else:
        raise SystemExit("bad stack")
    OpenAIInstrumentor().instrument()
except ImportError as ex:  # app keeps running uninstrumented, as under auto-instrumentation
    INSTRUMENT_ERROR = f"{type(ex).__name__}: {ex}"

import openai  # noqa: E402

client = openai.OpenAI(base_url=f"http://127.0.0.1:{port}/v1", api_key="sk-mock-not-a-key",
                       max_retries=0)
TOOLS_CHAT = [{"type": "function", "function": {"name": "any_tool", "description": "x",
                                                "parameters": {"type": "object", "properties": {}}}}]
TOOLS_RESP = [{"type": "function", "name": "any_tool", "description": "x",
               "parameters": {"type": "object", "properties": {}}}]


def call(route):
    api, stream = ROUTES[route]
    if api == "chat":
        kw = dict(model=route, messages=[{"role": "user", "content": "USER_PROMPT_MARKER"}],
                  tools=TOOLS_CHAT, stream=stream)
        if stream:
            kw["stream_options"] = {"include_usage": True}
        r = client.chat.completions.create(**kw)
        if stream:
            got = {}
            for ch in r:
                for c in ch.choices:
                    for tc in (c.delta.tool_calls or []):
                        g = got.setdefault(tc.index, {"name": "", "arguments": ""})
                        if tc.function and tc.function.name:
                            g["name"] = tc.function.name
                        if tc.function and tc.function.arguments:
                            g["arguments"] += tc.function.arguments
            return [(g["name"], g["arguments"]) for _, g in sorted(got.items())]
        return [(t.function.name, t.function.arguments) for t in r.choices[0].message.tool_calls]
    kw = dict(model=route, input="USER_PROMPT_MARKER", tools=TOOLS_RESP, stream=stream)
    r = client.responses.create(**kw)
    if stream:
        final = None
        for ev in r:
            if ev.type == "response.completed":
                final = ev.response
        r = final
    return [(o.name, o.arguments) for o in r.output if o.type == "function_call"]


def to_jsonable(v):
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    if isinstance(v, dict) or hasattr(v, "items"):
        return {str(k): to_jsonable(x) for k, x in dict(v).items()}
    if isinstance(v, (list, tuple)):
        return [to_jsonable(x) for x in v]
    return repr(v)


def dump():
    spans = []
    for s in span_exp.get_finished_spans():
        spans.append({"name": s.name, "attributes": to_jsonable(s.attributes or {}),
                      "events": [{"name": e.name, "attributes": to_jsonable(e.attributes or {})}
                                 for e in s.events]})
    logs = []
    for item in log_exp.get_finished_logs():
        lr = getattr(item, "log_record", item)
        logs.append({"event_name": getattr(lr, "event_name", None),
                     "attributes": to_jsonable(lr.attributes or {}),
                     "body": to_jsonable(lr.body)})
    return {"spans": spans, "logs": logs}


def strings(obj, path, out):
    """Collect (path, string) for every string, descending into JSON-in-strings."""
    if isinstance(obj, str):
        out.append((path, obj))
        t = obj.strip()
        if t[:1] in "[{":
            try:
                strings(json.loads(t), path + "<json>", out)
            except Exception:
                pass
    elif isinstance(obj, dict):
        out.append((path, obj))
        for k, v in obj.items():
            strings(v, f"{path}.{k}", out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            strings(v, f"{path}[{i}]", out)


def check(route, d, spans_only=False):
    flat = []
    for i, s in enumerate(d["spans"]):
        strings(s["attributes"], f"span[{s['name']}].attr", flat)
        for e in s["events"]:
            strings(e["attributes"], f"span[{s['name']}].event[{e['name']}]", flat)
    for l in ([] if spans_only else d["logs"]):
        strings({"attributes": l["attributes"], "body": l["body"]}, f"log[{l['event_name']}]", flat)
    res = []
    for cid, name, args in calls_for(route):
        a = json.loads(args)
        b, e = a["begin"], a["end"]
        objs = [(p, s) for p, s in flat if isinstance(s, dict)]
        flat_s = [(p, s) for p, s in flat if isinstance(s, str)]
        name_locs = sorted({p for p, s in flat_s if name in s})
        has_b = [p for p, s in flat_s if b in s]
        has_e = [p for p, s in flat_s if e in s]
        full = [p for p, s in flat_s if args in s] + [p for p, o in objs if o == a]
        # args may also appear re-serialised (different whitespace) or as a parsed object
        if not full:
            for p, s in flat_s:
                if b in s and e in s and (a.get("content", "") in s):
                    full.append(p)
        if full:
            st = "complete"
        elif has_b:
            st = "truncated"
        elif has_e:
            st = "tail_only"
        else:
            st = "missing"
        maxlen = max([len(s) for p, s in flat_s if b in s] or [0])
        res.append({"call": name, "name_seen": bool(name_locs), "args": st,
                    "name_locs": name_locs[:4], "arg_locs": sorted(set(full or has_b))[:4],
                    "longest_arg_string": maxlen, "args_len": len(args)})
    return res


os.makedirs(outdir, exist_ok=True)
for route in ROUTES:
    span_exp.clear()
    log_exp.clear()
    err = None
    client_seen = []
    try:
        client_seen = call(route)
    except Exception as ex:  # record, keep going
        err = f"{type(ex).__name__}: {ex}"[:300]
    tp.force_flush()
    lp.force_flush()
    d = dump()
    with open(os.path.join(outdir, f"{stack}__{setting}__{route}.json"), "w") as f:
        json.dump(d, f, indent=1)
    truth = calls_for(route)
    client_ok = [(n, a) for _, n, a in truth] == client_seen
    print(json.dumps({"stack": stack, "setting": setting, "route": route,
                      "n_spans": len(d["spans"]), "span_names": [s["name"] for s in d["spans"]],
                      "n_logs": len(d["logs"]), "client_got_all": client_ok, "error": err, "instrument_error": INSTRUMENT_ERROR,
                      "calls": check(route, d), "calls_spans_only": check(route, d, True)}), flush=True)
