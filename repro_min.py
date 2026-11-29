"""Minimal repro: what an openai-v2 trace holds for one tool call.
Needs mock_server.py running on 127.0.0.1:18084.
  python repro_min.py chat   -> Chat Completions, one tool call
  python repro_min.py resp   -> Responses API, one function call
Prints every span attribute and log record; grep the output for tool_."""
import json
import sys

from opentelemetry import trace, _logs
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk._logs import LoggerProvider
from opentelemetry.sdk._logs.export import SimpleLogRecordProcessor, InMemoryLogRecordExporter

se, le = InMemorySpanExporter(), InMemoryLogRecordExporter()
tp = TracerProvider(); tp.add_span_processor(SimpleSpanProcessor(se)); trace.set_tracer_provider(tp)
lp = LoggerProvider(); lp.add_log_record_processor(SimpleLogRecordProcessor(le)); _logs.set_logger_provider(lp)

from opentelemetry.instrumentation.openai_v2 import OpenAIInstrumentor
OpenAIInstrumentor().instrument()
import openai

c = openai.OpenAI(base_url="http://127.0.0.1:18084/v1", api_key="x", max_retries=0)
if sys.argv[1] == "chat":
    r = c.chat.completions.create(model="chat_one", messages=[{"role": "user", "content": "hi"}])
    print("returned:", r.choices[0].message.tool_calls[0].function.name)
else:
    r = c.responses.create(model="resp_one", input="hi")
    print("returned:", r.output[0].name)
print("spans:", len(se.get_finished_spans()))
for s in se.get_finished_spans():
    print(" span", s.name, json.dumps(dict(s.attributes), default=str))
logs = le.get_finished_logs()
print("log records:", len(logs))
for l in logs:
    lr = getattr(l, "log_record", l)
    print(" log", getattr(lr, "event_name", None), json.dumps(dict(lr.attributes or {}), default=str))
