import assert from "node:assert/strict";
import test from "node:test";
import { ask } from "../src/chat.js";

test("sends the conversation with a bearer token and decodes fragmented UTF-8 events in order", async t => {
  const bytes = new TextEncoder().encode([
    '{"type":"tool_call","id":"c1","name":"DiscoverArtifacts"}',
    '{"type":"tool_result","id":"c1","name":"DiscoverArtifacts","arguments":"{}","result":"x","ok":true}\r\n',
    '{"type":"delta","text":"café"}', '{"type":"delta","text":"!"}', '{"type":"done"}',
  ].join("\n"));
  const messages = [{ role: "user", content: "Earlier" }, { role: "assistant", content: "Reply" },
    { role: "user", content: "What changed?" }];
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "/api/chat");
    assert.equal(options.method, "POST");
    assert.equal(options.headers.Authorization, "Bearer test-token");
    assert.deepEqual(JSON.parse(options.body), { messages });
    return new Response(new ReadableStream({
      start(controller) {
        for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
        controller.close();
      },
    }));
  });
  const events = [];
  await ask(messages, "test-token", event => events.push(event));
  assert.deepEqual(events.map(e => e.type), ["tool_call", "tool_result", "delta", "delta"]);
  assert.equal(events.filter(e => e.type === "delta").map(e => e.text).join(""), "café!");
});

for (const [name, body, status, failure] of [
  ["API error event", '{"type":"error","message":"Agent unavailable"}\n{"type":"done"}', 200, /Agent unavailable/],
  ["truncated stream", '{"type":"delta","text":"partial"}\n', 200, /ended before completion/],
  ["unknown event", '{"type":"surprise"}\n{"type":"done"}', 200, /Unexpected event/],
  ["rejected token", "Unauthorized", 401, /HTTP 401\)\.$/],
  ["error detail", '{"detail":{"code":"fabric_consent_required","message":"Grant consent"}}', 403, /HTTP 403\): Grant consent/],
]) {
  test(name, async t => {
    t.mock.method(globalThis, "fetch", async () => new Response(body, { status }));
    await assert.rejects(ask([{ role: "user", content: "Q" }], "test-token", () => {}), failure);
  });
}
