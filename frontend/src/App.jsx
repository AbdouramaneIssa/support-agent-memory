import { useCallback, useEffect, useMemo, useState } from "react";
import { forgetCustomer, listCustomers, readMemory, sendChat } from "./api.js";
import { describeStep, statusLabel, totalRecords } from "./format.js";

const TRAP_QUESTION = "What is my address?";

export default function App() {
  const [customers, setCustomers] = useState([]);
  const [customerId, setCustomerId] = useState("");
  const [brand, setBrand] = useState("");
  const [memory, setMemory] = useState({ facts: [], summaries: [], count: {} });
  const [messages, setMessages] = useState([]);
  const [trace, setTrace] = useState([]);
  const [lastCost, setLastCost] = useState(null);
  const [input, setInput] = useState("");
  const [model, setModel] = useState("large");
  const [defence, setDefence] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState(null);
  const [confirmForget, setConfirmForget] = useState(false);

  const refreshCustomers = useCallback(async (keepId = "") => {
    const list = await listCustomers();
    setCustomers(list);
    return list;
  }, []);

  const refreshMemory = useCallback(async (id) => {
    if (!id) return;
    setMemory(await readMemory(id));
  }, []);

  useEffect(() => {
    let active = true;
    listCustomers()
      .then((list) => {
        if (!active) return;
        setCustomers(list);
        if (list.length) {
          setCustomerId(list[0].customer_id);
          setBrand(list[0].brand);
        }
      })
      .catch((err) => active && setError(err.message));
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (customerId) {
      refreshMemory(customerId).catch((err) => setError(err.message));
    }
  }, [customerId, refreshMemory]);

  const options = useMemo(() => {
    const list = [...customers];
    if (customerId && !list.some((c) => c.customer_id === customerId)) {
      list.unshift({ customer_id: customerId, brand });
    }
    return list;
  }, [customers, customerId, brand]);

  function selectCustomer(id) {
    setCustomerId(id);
    const found = customers.find((c) => c.customer_id === id);
    if (found) setBrand(found.brand);
    setMessages([]);
    setTrace([]);
    setLastCost(null);
    setNotice(null);
    setConfirmForget(false);
    setError("");
  }

  async function send(text) {
    const message = text.trim();
    if (!message || !customerId || busy) return;
    setError("");
    setBusy(true);
    setMessages((prev) => [...prev, { role: "customer", text: message }]);
    setInput("");
    try {
      const r = await sendChat({
        customerId, brand, message, model, defence,
      });
      setMessages((prev) => [...prev, {
        role: "agent", text: r.reply, route: r.route, knows: r.knows,
        handoff: r.handoff, tokens: r.tokens, seconds: r.seconds,
      }]);
      setTrace(r.trace || []);
      setLastCost({ tokens: r.tokens, seconds: r.seconds });
      await refreshMemory(customerId);
    } catch (err) {
      setError(err.message);
      setMessages((prev) => prev.slice(0, -1));
    } finally {
      setBusy(false);
    }
  }

  async function forget() {
    if (!customerId || busy) return;
    setError("");
    setBusy(true);
    try {
      const result = await forgetCustomer(customerId);
      setNotice(result);
      setMessages([]);
      setTrace([]);
      setLastCost(null);
      setInput("");
      setConfirmForget(false);
      await Promise.all([refreshMemory(customerId), refreshCustomers(customerId)]);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const currentFacts = memory.facts || [];
  const activeFacts = currentFacts.filter((f) => !f.superseded);
  const replacedFacts = currentFacts.filter((f) => f.superseded);
  const summaries = memory.summaries || [];
  const count = memory.count || {};
  const steps = trace.map((step, i) => ({ ...describeStep(step), key: i }));

  return (
    <div className="app">
      <header className="topbar">
        <div>
          <h1>Support agent with memory</h1>
          <p className="subtitle">
            {brand ? `${brand} support console` : "Support console"}
            {customerId && <span className="customer-tag">{customerId}</span>}
          </p>
        </div>
        <div className="controls">
          <label>
            Model
            <select value={model} onChange={(e) => setModel(e.target.value)}>
              <option value="large">large (qwen2.5:7b)</option>
              <option value="small">small (qwen2.5:3b)</option>
            </select>
          </label>
          <label className="toggle">
            <input type="checkbox" checked={defence}
              onChange={(e) => setDefence(e.target.checked)} />
            Poisoning defence
          </label>
        </div>
      </header>

      {error && <div className="banner bad" role="alert">{error}</div>}
      {notice && (
        <div className="banner good">
          Forget me completed: <strong>{totalRecords(notice.before)}</strong> records
          before → <strong>{totalRecords(notice.after)}</strong> after
          {" · "}
          <button className="inline" onClick={() => send(TRAP_QUESTION)}
            disabled={busy}>Ask trap question</button>
        </div>
      )}
      {confirmForget && (
        <div className="banner confirm" role="alertdialog">
          Delete all stored memory for <strong>{customerId}</strong>?
          {" "}
          <button className="inline" onClick={forget} disabled={busy}>
            Confirm delete
          </button>
          {" "}
          <button className="inline" onClick={() => setConfirmForget(false)}
            disabled={busy}>Cancel</button>
        </div>
      )}

      <main className="panels">
        <section className="panel">
          <div className="panel-head">
            <h2>Chat</h2>
            <select aria-label="Customer"
              value={customerId} onChange={(e) => selectCustomer(e.target.value)}>
              {!options.length && <option value="">No customers yet</option>}
              {options.map((c) => (
                <option key={c.customer_id} value={c.customer_id}>
                  {c.customer_id} · {c.brand}
                </option>
              ))}
            </select>
          </div>

          <div className="conversation" aria-live="polite">
            {!messages.length && (
              <p className="empty">Choose a customer and send a message.</p>
            )}
            {messages.map((m, i) => (
              <div key={i} className={`bubble ${m.role}`}>
                <span className="who">
                  {m.role === "customer" ? "Customer"
                    : m.role === "system" ? "System" : (brand || "Agent")}
                </span>
                <p>{m.text}</p>
                {m.role === "agent" && (
                  <div className="meta">
                    <span className={`pill ${m.handoff ? "warn" : ""}`}>
                      {m.route}
                    </span>
                    <span>{m.knows ? "knows" : "does not know"}</span>
                    <span>{m.tokens} tok · {m.seconds}s</span>
                  </div>
                )}
              </div>
            ))}
            {busy && <p className="empty">Thinking…</p>}
          </div>

          <form className="composer" onSubmit={(e) => {
            e.preventDefault();
            send(input);
          }}>
            <input value={input} onChange={(e) => setInput(e.target.value)}
              placeholder="Write a message to the agent…" disabled={busy || !customerId} />
            <button type="submit" disabled={busy || !customerId || !input.trim()}>
              Send
            </button>
            <button type="button" className="danger"
              onClick={() => setConfirmForget(true)}
              disabled={busy || !customerId || confirmForget}>
              Forget me
            </button>
          </form>
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2>Live memory</h2>
            <span className="count">
              {count.facts || 0} facts · {count.summaries || 0} summaries ·
              {" "}{count.vectors || 0} vectors
            </span>
          </div>
          <div className="scroll">
            <h3>Current facts</h3>
            {!activeFacts.length && <p className="empty">No current facts.</p>}
            {activeFacts.map((f) => (
              <div className="fact" key={f.fact_id}>
                <div className="fact-top">
                  <strong>{f.fact_type}</strong>
                  <span className={`pill ${f.status === "confirmed_by_brand"
                    ? "good" : "warn"}`}>{statusLabel(f.status)}</span>
                </div>
                <div>{f.value}</div>
                <small>since {(f.valid_from || "").slice(0, 10)}</small>
              </div>
            ))}

            {!!replacedFacts.length && (
              <>
                <h3>Replaced facts</h3>
                {replacedFacts.map((f) => (
                  <div className="fact replaced" key={f.fact_id}>
                    <div className="fact-top"><strong>{f.fact_type}</strong></div>
                    <div>{f.value}</div>
                    <small>since {(f.valid_from || "").slice(0, 10)}</small>
                  </div>
                ))}
              </>
            )}

            <h3>Past sessions</h3>
            {!summaries.length && <p className="empty">No session summaries.</p>}
            {summaries.map((s) => (
              <div className="summary" key={s.summary_id}>
                <small>Session {s.session_no} · {(s.session_date || "").slice(0, 10)}</small>
                <p>{s.summary}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="panel">
          <div className="panel-head">
            <h2>Agent trace</h2>
            {lastCost && <span className="count">
              {lastCost.tokens} tok · {lastCost.seconds}s
            </span>}
          </div>
          <div className="scroll">
            {!steps.length && <p className="empty">Send a message to see the steps.</p>}
            {steps.map((s) => (
              <div className={`step ${s.tone}`} key={s.key}>
                <strong>{s.title}</strong>
                {s.detail && <pre>{s.detail}</pre>}
              </div>
            ))}
          </div>
        </section>
      </main>
    </div>
  );
}
