const EVENT_TYPES = new Set(["delta", "tool_call", "tool_result"]);

/**
 * Sends the conversation and streams NDJSON events to `onEvent`.
 * `messages` is [{ role: "user" | "assistant", content }], ending with the new question.
 */
export async function ask(messages, accessToken, onEvent, signal) {
  const response = await fetch("/api/chat", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
      Accept: "application/x-ndjson",
    },
    body: JSON.stringify({ messages }),
    signal,
  });
  if (!response.ok) {
    let detail = "";
    try {
      const body = (await response.json())?.detail;
      detail = typeof body === "string" ? body : body?.message ?? "";
    } catch {
      // Non-JSON error bodies fall back to the status code alone.
    }
    throw new Error(`Chat request failed (HTTP ${response.status})${detail ? `: ${detail}` : "."}`);
  }
  if (!response.body) throw new Error("No answer stream received.");

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      const lines = (pending + (value ?? "")).split("\n");
      pending = done ? "" : lines.pop();
      for (const line of lines) {
        if (!line.trim()) continue;
        const event = JSON.parse(line);
        if (event?.type === "done") return;
        if (event?.type === "error") throw new Error(event.message || "The API reported an error.");
        if (!EVENT_TYPES.has(event?.type)) throw new Error("Unexpected event in the answer stream.");
        onEvent(event);
      }
      if (done) throw new Error("The answer stream ended before completion.");
    }
  } finally {
    try {
      await reader.cancel();
    } finally {
      reader.releaseLock();
    }
  }
}
