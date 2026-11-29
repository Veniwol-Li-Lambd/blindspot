#!/bin/bash
# Create the five venvs run_all.py expects, next to this file. PyPI only.
set -e
cd "$(dirname "$0")"
for s in v2 v2_repro oi tl gn; do [ -x venv_$s/bin/pip ] || python3 -m venv venv_$s; done
C="openai==3.60.0 opentelemetry-sdk==1.45.2"
# openai-v2, pinned so it imports (util-genai 1.1b0 + httpx)
venv_v2/bin/pip -q install $C httpx==0.29.0 opentelemetry-instrumentation-openai-v2==2.4b0 opentelemetry-util-genai==1.1b0
# openai-v2, plain install (what pip resolves today)
venv_v2_repro/bin/pip -q install $C opentelemetry-distro opentelemetry-instrumentation-openai-v2==2.4b0
venv_oi/bin/pip -q install $C openinference-instrumentation-openai==0.1.77
venv_tl/bin/pip -q install $C opentelemetry-instrumentation-openai==0.63.1
# successor of openai-v2 (opentelemetry-python-genai)
venv_gn/bin/pip -q install $C opentelemetry-instrumentation-genai-openai==1.3b0
for s in v2 v2_repro oi tl gn; do echo "== $s"; venv_$s/bin/pip list 2>/dev/null | grep -iE "^(openai|httpx|opentelemetry|openinference)"; done
