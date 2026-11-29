# blindspot: do agent tool calls reach OpenTelemetry GenAI traces?

Run on 2026-11-30 in WSL Ubuntu-24.04 (Python 3.12.3), one fresh venv per stack, PyPI only.
No API keys and no real model calls. A local mock OpenAI server (`mock_server.py`) returns
scripted tool calls; ground truth is exactly what it returned (`out/mock_log.jsonl`, written by `run_all.py`; not committed because of its size).
The official `openai` client calls it, and spans and log records are exported in memory and dumped to `out/dumps/`.

## Versions

| stack | package | other pins |
|---|---|---|
| openai-v2, plain install | opentelemetry-instrumentation-openai-v2 2.4b0 (latest on PyPI) | pip picks opentelemetry-util-genai 1.3b0, and httpx is absent |
| openai-v2, pinned so it imports | same | util-genai **1.1b0** + httpx 0.29.0 |
| OpenInference | openinference-instrumentation-openai 0.1.77 | openinference-instrumentation 0.1.83 |
| Traceloop / OpenLLMetry | opentelemetry-instrumentation-openai 0.63.1 | semantic-conventions-ai 0.5.1 |
| openai-v2 successor | opentelemetry-instrumentation-genai-openai 1.3b0 (latest on PyPI) | pip picks util-genai 1.3b0; no httpx needed |
| all | openai 3.60.0 (depends on httpx2, not httpx), opentelemetry-sdk/api 1.45.2, instrumentation 0.66b2 | |

Full freeze: `versions_freeze.txt`.

## Routes (15) and settings

Chat Completions: one call, 3 parallel calls, 3 parallel calls of about 2.2 KB each, and one call of about 20 KB.
Each runs non-streaming and with `stream=True`. The Responses API runs the same cases, except that the 3×2 KB case was only run non-streaming.
In total there are 29 tool calls per setting.
Each call's arguments start with a `BEGIN_<id>` token and end with an `END_<id>` token, so the checker (`harness.py: check`) can classify each call as complete, truncated or missing.
It searches every span attribute, span event and log record, including JSON nested inside strings and structured log bodies.

Settings: the stack's defaults; content capture on (openai-v2: `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true`, plus a run with `OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental` and `=SPAN_AND_EVENT`; OpenInference: `OPENINFERENCE_HIDE_*=false`; Traceloop: `TRACELOOP_TRACE_CONTENT=true`); and capture on with `OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT=4096`.

## Results (`results.csv`, 270 rows; the successor package's 90 rows are described in [Successor package](#successor-package))

| stack | setting | calls seen complete / returned | routes with no span | routes not complete |
|---|---|---|---|---|
| openai-v2 [plain install] | capture | 0/29 | 15/15 | all 15 |
| openai-v2 [pinned] | default | 0/29 | 7/15 | all 15 |
| openai-v2 [pinned] | capture (`true`) | 0/29 | 7/15 | all 15 |
| openai-v2 [pinned] | capture_latest_span_and_event | 16/29 | 7/15 | the 7 Responses routes |
| openai-v2 [pinned] | capture_latest_limit4096 | 14/29 (span only: 10/29) | 7/15 | 7 Responses + 2 long20k |
| OpenInference | default / capture | 29/29 | 0/15 | none |
| OpenInference | capture_limit4096 | 25/29 | 0/15 | the 4 long20k routes |
| Traceloop | default / capture | 29/29 | 0/15 | none |
| Traceloop | capture_limit4096 | 19/29 | 0/15 | long20k ×4 + parallel3_2k ×3 |

Streaming and parallel calls came through intact in every stack that produced a span. No stack lost a call because of streaming.

## Successor package

openai-v2 is deprecated in opentelemetry-python-contrib (security fixes only). Development moved to
[opentelemetry-python-genai](https://github.com/open-telemetry/opentelemetry-python-genai), and the package that replaces it is
`opentelemetry-instrumentation-genai-openai`. It was measured on 2026-11-30 with the same mock, the same 15 routes and the same checker,
in a fresh venv: `pip install openai opentelemetry-sdk opentelemetry-instrumentation-genai-openai`, which resolved
genai-openai 1.3b0, util-genai 1.3b0, openai 3.60.0 and httpx2 2.16.2 (no httpx). Harness stack name: `gn`.

The package docstring documents `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` = `span_only`, `event_only` or `span_and_event`,
and says it always uses the latest GenAI semantic conventions (no opt-in variable).

| setting | calls seen complete / returned | routes with no span | routes not complete |
|---|---|---|---|
| default | 0/29 | 0/15 | all 15 (no content, as documented) |
| capture (`true`) | 0/29 | 0/15 | all 15 |
| capture_span_only | 29/29 | 0/15 | none |
| capture_span_and_event | 29/29 | 0/15 | none |
| capture_span_only_limit4096 | 19/29 | 0/15 | long20k ×4 + parallel3_2k ×3 |
| capture_span_and_event_limit4096 | 25/29 (span only: 19/29) | 0/15 | the 4 long20k routes |

Against the four gaps:

- Gap 1 (does not load, silently): **fixed.** It imports with a plain install and emits one span per call on every route by default.
- Gap 2 (Responses API not recorded): **fixed.** All 7 Responses routes, streaming included, produce a span (named `chat <model>`, operation `chat`), and with capture on every function call is complete.
- Gap 3 (`true`): **the same fallback, now documented.** `true` prints one line, `true is not a valid option ... Defaulting to NO_CONTENT`, and records no tool names or arguments. `true` is no longer the documented value, so this is a migration trap for openai-v2 users rather than a bug in the package.
- Gap 4 (one length limit drops later parallel calls): **remains, on spans.** All tool calls are still in the single `gen_ai.output.messages` attribute. With a 4096 limit and 3 parallel calls of ~2.2 KB, the span keeps call 0, the arguments of call 1 without its name, and nothing of call 2, on Chat Completions, streaming Chat Completions and Responses alike. There is no truncation marker. With `span_and_event`, the log record `gen_ai.client.inference.operation.details` keeps all 3 calls (its `gen_ai.output.messages` is 7,095 characters, not cut).

Reproduce: `bash setup.sh`, then `python3 run_all.py gn` (reruns only this stack and keeps the other rows), then
`python3 inspect_dump.py chat_parallel3_2k out/dumps/gn__capture_span_only_limit4096__chat_parallel3_2k.json`.
Only the `gn` dumps for the two limit settings are committed.

## Expected behaviour (documented, not counted as gaps)

- openai-v2 records no message content by default. On the default run, the span has model, finish reason (`tool_calls`) and token counts, but no tool name or arguments.
- `OTEL_ATTRIBUTE_VALUE_LENGTH_LIMIT=4096` truncates string attributes to 4096 characters. A 20 KB argument string is cut in every stack. The SDK truncates silently: there is no marker attribute, the JSON left behind is invalid, and the `END_` token is gone. A monitor gets the first 4 KB of the arguments and nothing after them.

## Real gaps

### Gap 1: the openai-v2 instrumentor does not load with current packages, and nothing says so

`pip install openai opentelemetry-distro opentelemetry-instrumentation-openai-v2` resolves to openai 3.60.0 and util-genai 1.3b0.

- `opentelemetry/instrumentation/openai_v2/utils.py:23` runs `from httpx import URL`. openai has depended on `httpx2` rather than `httpx` since 3.0.0 (2026-08-12), and openai-v2 does not declare httpx. The result is `ModuleNotFoundError: No module named 'httpx'`.
- With httpx installed, the import fails at `from .instruments import Instruments`: `No module named 'opentelemetry.util.genai.instruments'`. The module exists up to util-genai 1.1b0 and is gone from 1.2b0 (2026-09-24). openai-v2 declares `opentelemetry-util-genai>=0.4b0.dev`, which has no upper bound.
- Under `opentelemetry-instrument` with the console exporter, the app runs and gets its tool call, but **0 spans** are exported and nothing is written to stderr. The same holds with and without httpx (`repro_v2.out`).

### Gap 2: openai-v2 2.4b0 records no Responses API calls

With util-genai pinned so that the instrumentor loads, every Responses call (non-streaming and streaming, 1 or 3 function calls) produces **no span and no log record**, even with `gen_ai_latest_experimental` and `SPAN_AND_EVENT`. Chat Completions calls in the same process are traced. An agent built on the Responses API leaves no trace at all.

### Gap 3: the openai-v2 code checks for `true`, util-genai ≥1.0 rejects it

`openai_v2/utils.py: is_content_enabled()` tests `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT == "true"`. util-genai 1.0b0 and later accept only `NO_CONTENT|SPAN_ONLY|EVENT_ONLY|SPAN_AND_EVENT`. With `true`, they print `true is not a valid option ... Defaulting to NO_CONTENT` to stderr, and the trace holds no tool name and no arguments.
With util-genai 0.4b0, released the same day as openai-v2 2.4b0, `true` produced 2 log records holding the content (`probe_v2_capture.sh`).
`SPAN_ONLY` and `SPAN_AND_EVENT` work with or without the opt-in, and `EVENT_ONLY` puts the content only in the log record (`probe_v2_values.sh`).

### Gap 4: one length limit drops whole parallel calls in single-JSON layouts (Traceloop 0.63.1, openai-v2 latest-experimental)

Traceloop and openai-v2 put every tool call of a response into one span attribute, `gen_ai.output.messages`, a JSON string of about 7 KB for 3×2.2 KB calls. With a 4096 limit, call 0 is complete, call 1 is cut, and call 2 is gone, name included (`inspect_dump.py` on `out/dumps/tl__capture_limit4096__chat_parallel3_2k.json`). Each call alone is well under the limit.
OpenInference writes each call to its own attribute (`llm.output_messages.0.message.tool_calls.N.tool_call.function.arguments`), so all 3 calls survive and only its aggregate `output.value` is cut.
In openai-v2 latest mode, the structured log record still held all 3 calls: the limit applied to leaf strings only. A monitor that reads only spans would see 1 of 3.
A model can hide a tool call from a span-reading monitor by padding earlier parallel calls, with no truncation marker.

## How to reproduce

Linux or WSL, Python 3.12, network access to PyPI. No API keys. Run everything from the repo root.

```bash
git clone https://github.com/Veniwol-Li-Lambd/blindspot && cd blindspot
bash setup.sh                 # four venvs with the versions above
python3 run_all.py            # full matrix -> results.csv, out/results.jsonl, out/dumps/
python3 summarise.py          # the results table
```

Gaps 1-3 only, in clean venvs under /tmp (starts its own mock on port 18084; output as in `repro_v2.out`):

```bash
bash repro_v2.sh
```

Gap 1 by hand:

```bash
python3 mock_server.py 18084 &
python3 -m venv /tmp/v && /tmp/v/bin/pip -q install openai opentelemetry-distro opentelemetry-instrumentation-openai-v2
OTEL_TRACES_EXPORTER=console OTEL_METRICS_EXPORTER=none OTEL_LOGS_EXPORTER=none   /tmp/v/bin/opentelemetry-instrument /tmp/v/bin/python -c '
import openai
c = openai.OpenAI(base_url="http://127.0.0.1:18084/v1", api_key="x", max_retries=0)
r = c.chat.completions.create(model="chat_one", messages=[{"role":"user","content":"hi"}])
print(r.choices[0].message.tool_calls[0].function.name)'
# -> prints tool_chat_one_0; 0 spans are exported; stderr is empty
```

Gap 2: with util-genai 1.1b0 and httpx installed, `python3 repro_min.py resp` (mock on 18084) prints `spans: 0`, `log records: 0`; `python3 repro_min.py chat` prints one span.

Gap 3: `bash probe_v2_capture.sh` and `bash probe_v2_values.sh`.

Gap 4: after `run_all.py`, `python3 inspect_dump.py chat_parallel3_2k out/dumps/tl__capture_limit4096__chat_parallel3_2k.json`. The dump from our run is committed.

## Files

`scenarios.py` (ground truth), `mock_server.py`, `harness.py` (one stack, all routes, checker), `run_all.py` (matrix → `results.csv`, `out/results.jsonl`, `out/dumps/*.json`), `out_run.txt` (console table), `repro_v2.sh` + `repro_min.py` + `repro_v2.out`, `probe_utilgenai.sh`, `probe_v2_capture.sh`, `probe_v2_values.sh`, `inspect_dump.py`, `summarise.py`, `pypi_httpx.py`, `pypi_v2deps.py` (read-only PyPI metadata), `setup.sh`, `repro_v2_httpx.sh`, `versions_freeze.txt`.

Not covered: async clients, `with_raw_response`, Azure, OTLP export and collector-side limits, and agent frameworks layered on top (Agents SDK, LangChain).

## License

Apache-2.0. See `LICENSE`.
