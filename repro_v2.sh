#!/bin/bash
# Minimal reproduction of the openai-v2 gaps. Clean venvs, PyPI only, no keys.
cd "$(dirname "$0")"
python3 mock_server.py 18084 & SRV=$!; sleep 1
APP='import openai
c = openai.OpenAI(base_url="http://127.0.0.1:18084/v1", api_key="x", max_retries=0)
r = c.chat.completions.create(model="chat_one", messages=[{"role":"user","content":"hi"}])
print("APP OK:", r.choices[0].message.tool_calls[0].function.name)'

echo "### Gap 1: plain install, auto-instrumentation"
for extra in "" "httpx"; do
  V=/tmp/r1_${extra:-plain}; rm -rf $V; python3 -m venv $V
  $V/bin/pip -q install openai opentelemetry-distro opentelemetry-instrumentation-openai-v2 $extra
  echo "-- extra=[${extra:-none}] $($V/bin/pip list 2>/dev/null | grep -E '^(openai|opentelemetry-util-genai|httpx) ' | tr -s ' ' | tr '\n' ' ')"
  OTEL_TRACES_EXPORTER=console OTEL_METRICS_EXPORTER=none OTEL_LOGS_EXPORTER=none \
  OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true \
    $V/bin/opentelemetry-instrument $V/bin/python -c "$APP" > /tmp/r1.out 2>&1
  echo "   app: $(grep -c 'APP OK' /tmp/r1.out) ok line(s); spans exported: $(grep -c '"trace_id"' /tmp/r1.out); stderr lines mentioning error: $(grep -ci 'error\|failed\|exception' /tmp/r1.out)"
  $V/bin/python -c "import opentelemetry.instrumentation.openai_v2" 2>&1 | tail -1 | sed 's/^/   manual import: /'
done

echo "### Gap 2 and 3: util-genai pinned so the instrumentor imports"
V=/tmp/r2; rm -rf $V; python3 -m venv $V
$V/bin/pip -q install openai httpx opentelemetry-sdk opentelemetry-instrumentation-openai-v2==2.4b0 "opentelemetry-util-genai==1.1b0"
echo "-- documented flag only: OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true"
OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true $V/bin/python repro_min.py chat
echo "-- same, util-genai 0.4b0 (released with openai-v2 2.4b0)"
V4=/tmp/r2u04; rm -rf $V4; python3 -m venv $V4
$V4/bin/pip -q install openai httpx opentelemetry-sdk opentelemetry-instrumentation-openai-v2==2.4b0 "opentelemetry-util-genai==0.4b0"
OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true $V4/bin/python repro_min.py chat
echo "-- Responses API, latest-experimental + SPAN_AND_EVENT"
OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=SPAN_AND_EVENT \
  $V/bin/python repro_min.py resp
kill $SRV
