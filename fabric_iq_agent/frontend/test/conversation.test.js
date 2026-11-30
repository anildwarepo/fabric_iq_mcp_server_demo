import assert from "node:assert/strict";
import test from "node:test";
import { applyEvent, loadConversations, saveConversations, toApiMessages } from "../src/conversation.js";

test("tool results attach to their call and text accumulates", () => {
  let m = { content: "", tools: [] };
  for (const e of [
    { type: "tool_call", id: "a", name: "DiscoverArtifacts" },
    { type: "tool_call", id: "b", name: "ExecuteQuery" },
    { type: "tool_call", id: "a", name: "DiscoverArtifacts" },
    { type: "tool_result", id: "b", name: "ExecuteQuery", arguments: "{\"q\":1}", result: "boom", ok: false },
    { type: "tool_result", id: "a", name: "DiscoverArtifacts", arguments: "{}", result: "found", ok: true },
    { type: "delta", text: "Done" }, { type: "delta", text: "." },
  ]) m = applyEvent(m, e);
  assert.deepEqual(m.tools.map(t => [t.id, t.status, t.result]), [["a", "ok", "found"], ["b", "error", "boom"]]);
  assert.equal(m.content, "Done.");
});

test("API history excludes tool payloads, failed and unfinished replies", () => {
  const sent = toApiMessages([
    { role: "user", content: "Q1" },
    { role: "assistant", content: "A1", status: "done", tools: [{ result: "secret rows" }] },
    { role: "user", content: "Q2" },
    { role: "assistant", content: "partial", status: "error", tools: [] },
    { role: "user", content: "Q3" },
  ]);
  assert.deepEqual(sent, [
    { role: "user", content: "Q1" }, { role: "assistant", content: "A1" },
    { role: "user", content: "Q2" }, { role: "user", content: "Q3" },
  ]);
});

test("history is isolated per account and empty chats are not saved", () => {
  const store = new Map();
  const storage = { getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, v), removeItem: k => store.delete(k) };
  saveConversations("alice", [
    { id: "1", updatedAt: 1, messages: [{ role: "user", content: "hi" }] },
    { id: "2", updatedAt: 2, messages: [] },
  ], storage);
  assert.deepEqual(loadConversations("alice", storage).map(c => c.id), ["1"]);
  assert.deepEqual(loadConversations("bob", storage), []);
});
