#!/bin/bash
# openai-v2 2.4b0, CAPTURE_MESSAGE_CONTENT=true (legacy semconv mode), chat_one,
# against each util-genai release that still imports. Prints what the trace holds.
cd "$(dirname "$0")"
python3 mock_server.py 18083 & SRV=$!; sleep 1
for u in 0.4b0 1.0b0 1.1b0; do
  V=/tmp/vp_$u
  [ -x $V/bin/python ] || { python3 -m venv $V; $V/bin/pip -q install "opentelemetry-util-genai==$u" opentelemetry-instrumentation-openai-v2==2.4b0 openai httpx opentelemetry-sdk 2>&1 | tail -1; }
  for mode in "true|" "SPAN_AND_EVENT|gen_ai_latest_experimental"; do
    cap=${mode%%|*}; opt=${mode#*|}
    env -u OTEL_SEMCONV_STABILITY_OPT_IN OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=$cap ${opt:+OTEL_SEMCONV_STABILITY_OPT_IN=$opt} \
      $V/bin/python harness.py v2 probe 18083 /tmp/probe_$u 2>/dev/null | python3 -c "
import json,sys
for l in sys.stdin:
    d=json.loads(l)
    if d['route'] in ('chat_one','chat_stream_parallel3'):
        print('util-genai $u', 'capture=$cap', 'opt_in=${opt:-none}', d['route'], 'spans',d['n_spans'],'logs',d['n_logs'], [c['args'] for c in d['calls']])"
  done
done
kill $SRV
