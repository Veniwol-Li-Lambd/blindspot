#!/bin/bash
# For each opentelemetry-util-genai release, does openai-v2 2.4b0 import?
cd "$(dirname "$0")"
for u in 0.4b0 1.0b0 1.1b0 1.2b0 1.3b0; do
  rm -rf /tmp/vp && python3 -m venv /tmp/vp
  /tmp/vp/bin/pip -q install "opentelemetry-util-genai==$u" opentelemetry-instrumentation-openai-v2==2.4b0 openai httpx opentelemetry-sdk 2>&1 | tail -1
  echo -n "util-genai $u (api $(/tmp/vp/bin/pip show opentelemetry-api 2>/dev/null | sed -n 's/^Version: //p')): "
  /tmp/vp/bin/python -c "from opentelemetry.instrumentation.openai_v2 import OpenAIInstrumentor; print('import OK')" 2>&1 | tail -1
done
