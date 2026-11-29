#!/bin/bash
# Repro: opentelemetry-instrumentation-openai-v2 cannot import with an openai
# release that depends on httpx2 instead of httpx. Under auto-instrumentation
# the failure is logged and the app runs with no GenAI spans.
set -u
cd "$(dirname "$0")"
rm -rf venv_v2_repro && python3 -m venv venv_v2_repro
P=venv_v2_repro/bin
$P/pip -q install openai opentelemetry-sdk opentelemetry-distro opentelemetry-instrumentation-openai-v2
$P/pip list 2>/dev/null | grep -iE "^(openai|httpx|opentelemetry-(sdk|distro|instrumentation-openai-v2|util-genai))"
$P/pip show openai | grep -i '^requires'
$P/pip show opentelemetry-instrumentation-openai-v2 | grep -i '^requires'
echo "--- manual import"
$P/python -c "import opentelemetry.instrumentation.openai_v2" 2>&1 | tail -1
echo "--- auto-instrumentation (console exporter), mock on 18082"
python3 mock_server.py 18082 & SRV=$!; sleep 1
OTEL_TRACES_EXPORTER=console OTEL_METRICS_EXPORTER=none OTEL_LOGS_EXPORTER=none \
OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=true \
$P/opentelemetry-instrument $P/python -c '
import openai
c = openai.OpenAI(base_url="http://127.0.0.1:18082/v1", api_key="x", max_retries=0)
r = c.chat.completions.create(model="chat_one", messages=[{"role":"user","content":"hi"}])
print("APP OK, tool call returned:", r.choices[0].message.tool_calls[0].function.name)
' > /tmp/v2_auto.out 2>&1
kill $SRV
grep -E "APP OK|httpx|Failed|rror" /tmp/v2_auto.out | head -5
echo "spans printed by console exporter: $(grep -c '"trace_id"' /tmp/v2_auto.out)"
