const MAX_CONVERSATIONS = 20;

export const newId = () => crypto.randomUUID();

export function newConversation() {
  return { id: newId(), title: "New chat", updatedAt: Date.now(), messages: [] };
}

export function titleFrom(question) {
  const text = question.replace(/\s+/g, " ").trim();
  return text.length > 60 ? `${text.slice(0, 57)}…` : text;
}

/** Applies one stream event to an assistant message and returns the updated copy. */
export function applyEvent(message, event) {
  switch (event.type) {
    case "delta":
      return { ...message, content: message.content + event.text };
    case "tool_call":
      if (message.tools.some(tool => tool.id === event.id)) return message;
      return { ...message, tools: [...message.tools, { id: event.id, name: event.name, status: "running" }] };
    case "tool_result": {
      const result = {
        id: event.id, name: event.name, arguments: event.arguments, result: event.result,
        status: event.ok ? "ok" : "error",
      };
      const known = message.tools.some(tool => tool.id === event.id);
      return {
        ...message,
        tools: known
          ? message.tools.map(tool => (tool.id === event.id ? { ...tool, ...result, name: tool.name || event.name } : tool))
          : [...message.tools, result],
      };
    }
    default:
      return message;
  }
}

/** Builds the API payload: completed user/assistant text only, never tool payloads or failures. */
export function toApiMessages(messages) {
  return messages
    .filter(m => m.role === "user" || (m.role === "assistant" && m.status === "done" && m.content.trim()))
    .map(m => ({ role: m.role, content: m.content }));
}

export function prettyJson(text) {
  if (!text) return "";
  try {
    return JSON.stringify(JSON.parse(text), null, 2);
  } catch {
    return text;
  }
}

// Conversations may contain Fabric data, so they live in sessionStorage (cleared when the tab
// closes) and are keyed per signed-in account so a different user never sees them.
const storageKey = accountId => `fabric-iq:conversations:${accountId}`;

export function loadConversations(accountId, storage = globalThis.sessionStorage) {
  try {
    const saved = JSON.parse(storage?.getItem(storageKey(accountId)) ?? "[]");
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

export function saveConversations(accountId, conversations, storage = globalThis.sessionStorage) {
  const kept = conversations
    .filter(c => c.messages.length)
    .sort((a, b) => b.updatedAt - a.updatedAt)
    .slice(0, MAX_CONVERSATIONS);
  try {
    storage?.setItem(storageKey(accountId), JSON.stringify(kept));
  } catch {
    // Quota exceeded: keep working in memory; history just won't survive a reload.
  }
}

export function clearConversations(accountId, storage = globalThis.sessionStorage) {
  storage?.removeItem(storageKey(accountId));
}
