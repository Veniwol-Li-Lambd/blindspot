#!/bin/bash
# openai-v2 2.4b0 + util-genai 1.1b0: which capture values put the tool call in the trace?
cd "$(dirname "$0")"
python3 mock_server.py 18085 & SRV=$!; sleep 1
sed 's/18084/18085/' repro_min.py > /tmp/repro_min_18085.py
for opt in "" gen_ai_latest_experimental; do
  for v in true SPAN_ONLY EVENT_ONLY SPAN_AND_EVENT; do
    out=$(env ${opt:+OTEL_SEMCONV_STABILITY_OPT_IN=$opt} OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT=$v /tmp/r2/bin/python /tmp/repro_min_18085.py chat 2>&1)
    echo "opt_in=${opt:-none} capture=$v -> logs=$(echo "$out" | sed -n 's/^log records: //p') tool_name_in_span=$(echo "$out" | grep '^ span' | grep -c tool_chat_one_0) warning=$(echo "$out" | grep -c 'not a valid option')"
  done
done
kill $SRV
