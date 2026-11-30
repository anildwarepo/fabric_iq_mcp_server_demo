import React, { useEffect, useMemo, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { initializeAuth } from "./auth.js";
import { ask } from "./chat.js";
import {
  applyEvent, clearConversations, loadConversations, newConversation, newId, prettyJson,
  saveConversations, titleFrom, toApiMessages,
} from "./conversation.js";
import "./style.css";

const FAQS = [
  { title: "Find content", prompt: "Find Power BI reports and semantic models with \"Sales\" in the name." },
  { title: "Explore a model", prompt: "List the tables, key columns and measures in the WWImportersSemanticModelFull semantic model." },
  { title: "Count records", prompt: "In workspace anildwa-fabric-ws, what is the count of orders in the WWImportersSemanticModelFull semantic model?" },
  { title: "Top N analysis", prompt: "Show the top 10 customers by total sales in WWImportersSemanticModelFull as a table." },
  { title: "Trend", prompt: "Show total sales by calendar year in WWImportersSemanticModelFull." },
  { title: "Report pages", prompt: "What pages and visuals are in my reports built on WWImportersSemanticModelFull?" },
];

const ABOUT = [
  ["Whose permissions are used?", "Yours. The server exchanges your sign-in for a delegated Power BI token, so Fabric applies your workspace access, row-level security and object-level security."],
  ["What can it do?", "Discover reports and semantic models, read their metadata and schema, search values and run read-only DAX queries. It cannot change anything."],
  ["What are the tool cards?", "Each card is a Fabric IQ MCP call the agent made, with the exact arguments and the raw response, so you can verify every answer."],
  ["Where is history kept?", "Only in this browser tab's session storage for your account. It is cleared when you sign out or close the tab."],
];

const Markdownish = ({ text }) => (
  <Markdown remarkPlugins={[remarkGfm]}
    components={{ a: props => <a {...props} target="_blank" rel="noopener noreferrer" /> }}>
    {text}
  </Markdown>
);

function shortToolName(name = "") {
  return name.replace(/^fabric_iq[_-]?/i, "") || "tool";
}

function ToolCard({ tool }) {
  const status = { running: "Running", ok: "Succeeded", error: "Failed" }[tool.status];
  return (
    <details className={`tool tool-${tool.status}`}>
      <summary>
        <span className="tool-icon" aria-hidden="true">{tool.status === "running" ? <span className="spinner" /> : "⚙"}</span>
        <span className="tool-name">{shortToolName(tool.name)}</span>
        <span className={`badge badge-${tool.status}`}>{status}</span>
      </summary>
      {tool.status === "running" ? <p className="muted">Waiting for Fabric IQ…</p> : <>
        <h4>Arguments</h4>
        <pre>{prettyJson(tool.arguments) || "{}"}</pre>
        <h4>Response</h4>
        <pre>{prettyJson(tool.result) || "(empty)"}</pre>
      </>}
    </details>
  );
}

function AssistantMessage({ message }) {
  const running = message.tools.filter(t => t.status === "running").length;
  return (
    <article className="msg msg-assistant">
      <div className="avatar avatar-bot" aria-hidden="true">IQ</div>
      <div className="msg-body">
        {message.tools.length > 0 && (
          <section className="tools" aria-label="Fabric IQ tool calls">
            <div className="tools-head">
              {running ? `Calling Fabric IQ… (${message.tools.length - running}/${message.tools.length} done)`
                : `Used ${message.tools.length} Fabric IQ tool call${message.tools.length === 1 ? "" : "s"}`}
            </div>
            {message.tools.map(tool => <ToolCard key={tool.id} tool={tool} />)}
          </section>
        )}
        {message.content
          ? <div className="markdown"><Markdownish text={message.content} /></div>
          : message.status === "streaming" && !message.tools.length && <p className="muted typing">Thinking<span>.</span><span>.</span><span>.</span></p>}
        {message.status === "error" && <p className="error" role="alert">{message.error}</p>}
        {message.status === "stopped" && <p className="muted">Stopped.</p>}
      </div>
    </article>
  );
}

function Welcome({ onPick }) {
  return (
    <div className="welcome">
      <h1>Ask about your Power BI data</h1>
      <p className="muted">Answers come from live Fabric data using your own permissions. Pick a question or type your own.</p>
      <div className="faq-grid">
        {FAQS.map(faq => (
          <button key={faq.title} className="faq-card" onClick={() => onPick(faq.prompt)}>
            <strong>{faq.title}</strong>
            <span>{faq.prompt}</span>
          </button>
        ))}
      </div>
      <div className="about">
        {ABOUT.map(([q, a]) => <details key={q}><summary>{q}</summary><p>{a}</p></details>)}
      </div>
    </div>
  );
}

function App({ auth }) {
  const accountId = auth.account?.homeAccountId;
  const [conversations, setConversations] = useState(() => (accountId ? loadConversations(accountId) : []));
  const [activeId, setActiveId] = useState(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const controller = useRef(null);
  const threadEnd = useRef(null);
  const input = useRef(null);

  const active = useMemo(
    () => conversations.find(c => c.id === activeId) ?? null, [conversations, activeId]);

  useEffect(() => { if (accountId) saveConversations(accountId, conversations); }, [accountId, conversations]);
  useEffect(() => { if (active?.messages.length) threadEnd.current?.scrollIntoView({ block: "end" }); }, [active?.messages]);

  const update = (id, change) => setConversations(all => all.map(c => (c.id === id ? change(c) : c)));
  const updateMessage = (conversationId, messageId, change) => update(conversationId, c => ({
    ...c, updatedAt: Date.now(), messages: c.messages.map(m => (m.id === messageId ? change(m) : m)),
  }));

  async function send(text) {
    const question = text.trim();
    if (!question || busy) return;
    const conversation = active ?? newConversation();
    const user = { id: newId(), role: "user", content: question };
    const reply = { id: newId(), role: "assistant", content: "", tools: [], status: "streaming" };
    const history = [...conversation.messages, user];
    const next = {
      ...conversation, updatedAt: Date.now(), messages: [...history, reply],
      title: conversation.messages.length ? conversation.title : titleFrom(question),
    };
    setConversations(all => [next, ...all.filter(c => c.id !== next.id)]);
    setActiveId(next.id);
    setDraft("");
    setNotice("");
    setBusy(true);
    const abort = new AbortController();
    controller.current = abort;
    try {
      const token = await auth.accessToken();
      if (!token) return;
      await ask(toApiMessages(history), token,
        event => updateMessage(next.id, reply.id, m => applyEvent(m, event)), abort.signal);
      updateMessage(next.id, reply.id, m => ({ ...m, status: "done" }));
    } catch (err) {
      updateMessage(next.id, reply.id, m => (abort.signal.aborted
        ? { ...m, status: "stopped" }
        : { ...m, status: "error", error: err.message }));
    } finally {
      controller.current = null;
      setBusy(false);
      input.current?.focus();
    }
  }

  function startNew() {
    if (busy) return;
    setActiveId(null);
    setDraft("");
    input.current?.focus();
  }

  function remove(id) {
    if (busy) return;
    setConversations(all => all.filter(c => c.id !== id));
    if (id === activeId) setActiveId(null);
  }

  async function signOut() {
    controller.current?.abort();
    clearConversations(accountId);
    try { await auth.signOut(); } catch (err) { setNotice(err.message); }
  }

  const recent = [...conversations].filter(c => c.messages.length).sort((a, b) => b.updatedAt - a.updatedAt);

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          <span className="logo" aria-hidden="true">◆</span>
          <span><strong>Fabric IQ</strong><small>Fabric Insights Agent</small></span>
        </div>
        <div className="user">
          <span className="avatar avatar-user" aria-hidden="true">{auth.account.username?.[0]?.toUpperCase()}</span>
          <span className="user-name">{auth.account.username}</span>
          <button className="btn btn-ghost" onClick={signOut}>Sign out</button>
        </div>
      </header>

      <aside className="sidebar">
        <button className="btn btn-primary btn-block" onClick={startNew} disabled={busy}>＋ New chat</button>
        <nav aria-label="Chat history">
          <h2>Recent</h2>
          {recent.length === 0 && <p className="muted small">No conversations yet.</p>}
          <ul className="history">
            {recent.map(c => (
              <li key={c.id} className={c.id === activeId ? "current" : ""}>
                <button className="history-item" onClick={() => !busy && setActiveId(c.id)} title={c.title}>{c.title}</button>
                <button className="icon-btn" aria-label={`Delete ${c.title}`} onClick={() => remove(c.id)} disabled={busy}>✕</button>
              </li>
            ))}
          </ul>
        </nav>
        <section aria-label="Frequently asked questions">
          <h2>FAQ</h2>
          <ul className="faq-list">
            {FAQS.map(f => (
              <li key={f.title}><button onClick={() => send(f.prompt)} disabled={busy} title={f.prompt}>{f.title}</button></li>
            ))}
          </ul>
        </section>
      </aside>

      <main className="chat">
        <div className="thread" aria-live="polite">
          {!active?.messages.length ? <Welcome onPick={send} /> : active.messages.map(m => (m.role === "user"
            ? <article key={m.id} className="msg msg-user"><div className="bubble">{m.content}</div></article>
            : <AssistantMessage key={m.id} message={m} />))}
          <div ref={threadEnd} />
        </div>

        <form className="composer" onSubmit={e => { e.preventDefault(); send(draft); }}>
          {notice && <p className="error" role="alert">{notice}</p>}
          <div className="composer-box">
            <textarea ref={input} rows="1" value={draft} placeholder="Ask about a report, semantic model or metric…"
              aria-label="Your question" disabled={busy}
              onChange={e => setDraft(e.target.value)}
              onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(draft); } }} />
            {busy
              ? <button type="button" className="btn btn-danger" onClick={() => controller.current?.abort()}>Stop</button>
              : <button className="btn btn-primary" disabled={!draft.trim()}>Send</button>}
          </div>
          <p className="muted small">Enter to send · Shift+Enter for a new line · Results respect your Fabric permissions and row-level security.</p>
        </form>
      </main>
    </div>
  );
}

function SignIn({ auth }) {
  const [error, setError] = useState("");
  return (
    <div className="signin">
      <div className="signin-card">
        <span className="logo logo-lg" aria-hidden="true">◆</span>
        <h1>Fabric IQ</h1>
        <p className="muted">Ask questions about your Power BI reports and semantic models. Sign in with your work account.</p>
        <button className="btn btn-primary" onClick={() => auth.signIn().catch(e => setError(e.message))}>Sign in with Microsoft</button>
        {error && <p className="error" role="alert">{error}</p>}
      </div>
    </div>
  );
}

const root = createRoot(document.getElementById("root"));
initializeAuth()
  .then(auth => root.render(auth.account ? <App auth={auth} /> : <SignIn auth={auth} />))
  .catch(error => root.render(<div className="signin"><div className="signin-card"><h1>Fabric IQ</h1><p className="error" role="alert">{error.message}</p></div></div>));
