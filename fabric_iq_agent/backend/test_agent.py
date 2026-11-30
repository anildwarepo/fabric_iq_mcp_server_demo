"""Exercise the real Agent Framework tool loop with synthetic HTTP responses."""
import json
import os
import unittest
from unittest.mock import patch

import httpx
from openai import AsyncOpenAI

from . import agent


class AgentTest(unittest.IsolatedAsyncioTestCase):
    async def test_model_discovers_and_calls_fabric_as_request_user(self):
        methods = []
        rounds = []

        def fabric(req):
            self.assertEqual(req.headers["Authorization"], "Bearer fake-user-token")
            data = json.loads(req.content)
            methods.append(data["method"])
            if "id" not in data:
                return httpx.Response(202)
            results = {
                "ping": {},
                "initialize": {"protocolVersion": "2025-11-25", "capabilities": {"tools": {}},
                               "serverInfo": {"name": "test", "version": "1"}},
                "tools/list": {"tools": [{"name": "DiscoverArtifacts", "description": "Find reports",
                                          "inputSchema": {"type": "object", "properties": {}}}]},
                "tools/call": {"content": [{"type": "text", "text": "Synthetic Report"}]},
            }
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": data["id"], "result": results[data["method"]]})

        def model(req):
            data = json.loads(req.content)
            self.assertEqual(req.headers["Authorization"], "Bearer fake-model-token")
            self.assertNotIn("fake-user-token", req.content.decode())
            rounds.append(data)
            if len(rounds) == 1:
                tool_name = data["tools"][0]["name"]
                chunks = [{"type": "response.output_item.added", "output_index": 0,
                           "item": {"type": "function_call", "id": "fc1", "call_id": "call1",
                                    "name": tool_name, "arguments": ""}},
                          {"type": "response.function_call_arguments.delta", "output_index": 0,
                           "item_id": "fc1", "delta": "{}"}]
            else:
                self.assertIn("Synthetic Report", str(data["input"]))
                chunks = [{"type": "response.output_text.delta", "output_index": 0,
                           "content_index": 0, "item_id": "msg1", "delta": "Found Synthetic Report."}]
            return httpx.Response(200, headers={"content-type": "text/event-stream"},
                                  text="".join(f"data: {json.dumps(c)}\n\n" for c in chunks))

        real_http = httpx.AsyncClient
        model_http = real_http(transport=httpx.MockTransport(model))
        mock_api = AsyncOpenAI(base_url="https://model.invalid/v1", api_key="fake-model-token", http_client=model_http, max_retries=0)
        history = [("user", "Earlier question"), ("assistant", "Earlier answer"), ("user", "Find reports")]
        with patch.dict(os.environ, AZURE_OPENAI_ENDPOINT="https://model.invalid", AZURE_OPENAI_CHAT_DEPLOYMENT_NAME="test"), \
                patch.object(agent, "AsyncOpenAI", return_value=mock_api), \
                patch.object(agent.httpx, "AsyncClient", side_effect=lambda **kw: real_http(transport=httpx.MockTransport(fabric), **kw)):
            events = [event async for event in agent.answer(history, "fake-user-token")]
        self.assertEqual([e["type"] for e in events], ["tool_call", "tool_result", "delta"])
        call, result, delta = events
        self.assertEqual(call["id"], result["id"])
        self.assertIn("DiscoverArtifacts", call["name"])
        self.assertEqual((result["arguments"], result["result"], result["ok"]), ("{}", "Synthetic Report", True))
        self.assertEqual(delta["text"], "Found Synthetic Report.")
        self.assertIn("Earlier answer", str(rounds[0]["input"]))
        self.assertIn("tools/call", methods)
        self.assertEqual(len(rounds), 2)

    def test_bounded_history_keeps_question_and_newest_turns(self):
        from .main import Turn, bounded_history
        with patch("backend.main.MAX_HISTORY_CHARS", 10):
            turns = [Turn(role="user", content="old" * 5), Turn(role="assistant", content="ok"),
                     Turn(role="user", content="question-that-is-long")]
            self.assertEqual(bounded_history(turns), [("user", "question-that-is-long")])
            turns[-1] = Turn(role="user", content="q")
            self.assertEqual(bounded_history(turns), [("assistant", "ok"), ("user", "q")])
