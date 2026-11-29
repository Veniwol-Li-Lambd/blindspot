"""Mock OpenAI-compatible server (stdlib only). The request's `model` field
names the route in scenarios.ROUTES; the response carries exactly the tool
calls in scenarios.calls_for(route). Every response body is appended to
out/mock_log.jsonl as ground truth."""
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from scenarios import calls_for  # noqa: E402

LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "mock_log.jsonl")
USAGE_CHAT = {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}
USAGE_RESP = {"input_tokens": 11, "output_tokens": 7, "total_tokens": 18,
              "input_tokens_details": {"cached_tokens": 0},
              "output_tokens_details": {"reasoning_tokens": 0}}


def chunks(s, n):
    return [s[i:i + n] for i in range(0, len(s), n)] or [""]


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _sse_start(self):
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close")
        self.end_headers()
        self.close_connection = True

    def _sse(self, data, event=None):
        s = ""
        if event:
            s += f"event: {event}\n"
        s += "data: " + (data if isinstance(data, str) else json.dumps(data)) + "\n\n"
        self.wfile.write(s.encode())
        self.wfile.flush()

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        route = req.get("model")
        calls = calls_for(route)
        stream = bool(req.get("stream"))
        with open(LOG, "a") as f:
            f.write(json.dumps({"path": self.path, "route": route, "stream": stream,
                                "calls": [{"id": c, "name": n, "arguments": a} for c, n, a in calls]}) + "\n")
        if self.path.endswith("/chat/completions"):
            return self.h_chat(route, calls, stream)
        if self.path.endswith("/responses"):
            return self.h_resp(route, calls, stream)
        self.send_response(404)
        self.send_header("content-length", "0")
        self.end_headers()

    # ---- Chat Completions
    def h_chat(self, route, calls, stream):
        base = {"id": f"chatcmpl-{route}", "created": int(time.time()), "model": route,
                "system_fingerprint": "fp_mock"}
        if not stream:
            msg = {"role": "assistant", "content": None, "refusal": None,
                   "tool_calls": [{"id": c, "type": "function",
                                   "function": {"name": n, "arguments": a}} for c, n, a in calls]}
            return self._json({**base, "object": "chat.completion",
                               "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls",
                                            "logprobs": None}],
                               "usage": USAGE_CHAT})
        self._sse_start()
        ck = {**base, "object": "chat.completion.chunk"}

        def emit(delta, finish=None):
            self._sse({**ck, "choices": [{"index": 0, "delta": delta, "finish_reason": finish,
                                          "logprobs": None}]})
        emit({"role": "assistant", "content": None})
        for idx, (c, n, a) in enumerate(calls):
            emit({"tool_calls": [{"index": idx, "id": c, "type": "function",
                                  "function": {"name": n, "arguments": ""}}]})
            for part in chunks(a, 64):
                emit({"tool_calls": [{"index": idx, "function": {"arguments": part}}]})
        emit({}, "tool_calls")
        self._sse({**ck, "choices": [], "usage": USAGE_CHAT})
        self._sse("[DONE]")

    # ---- Responses API
    def h_resp(self, route, calls, stream):
        items = [{"type": "function_call", "id": f"fc_{c}", "call_id": c, "name": n,
                  "arguments": a, "status": "completed"} for c, n, a in calls]
        resp = {"id": f"resp_{route}", "object": "response", "created_at": int(time.time()),
                "status": "completed", "model": route, "output": items, "usage": USAGE_RESP,
                "parallel_tool_calls": True, "tool_choice": "auto", "tools": [],
                "temperature": 1.0, "top_p": 1.0, "error": None, "incomplete_details": None,
                "instructions": None, "metadata": {}, "text": {"format": {"type": "text"}}}
        if not stream:
            return self._json(resp)
        self._sse_start()
        seq = [0]

        def ev(t, **kw):
            kw["type"] = t
            kw["sequence_number"] = seq[0]
            seq[0] += 1
            self._sse(kw, event=t)
        ev("response.created", response={**resp, "status": "in_progress", "output": [], "usage": None})
        ev("response.in_progress", response={**resp, "status": "in_progress", "output": [], "usage": None})
        for oi, it in enumerate(items):
            ev("response.output_item.added", output_index=oi,
               item={**it, "arguments": "", "status": "in_progress"})
            for part in chunks(it["arguments"], 64):
                ev("response.function_call_arguments.delta", item_id=it["id"], output_index=oi, delta=part)
            ev("response.function_call_arguments.done", item_id=it["id"], output_index=oi,
               arguments=it["arguments"])
            ev("response.output_item.done", output_index=oi, item=it)
        ev("response.completed", response=resp)


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18080
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
