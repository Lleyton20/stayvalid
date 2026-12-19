import { useState } from "react";
import { api } from "../lib/api";
import {
  MAX_MESSAGE_LENGTH,
  STARTER_QUESTIONS,
  appendExchange,
  canSend,
  guardrailLabel,
  type ChatMessage,
} from "../lib/chat";

/**
 * Dashboard chat panel for the guarded agent (ROADMAP Phase A step 5).
 *
 * Privacy by design, matching the backend contract: the conversation
 * lives only in this component's state — it is never written to
 * localStorage, a cookie, or the server — and "Clear conversation"
 * drops it immediately. The DSO disclaimer returned by the backend is
 * shown under the panel at all times, and a fired guardrail is labeled
 * in plain English on the reply it produced.
 */
export default function AgentChat() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [disclaimer, setDisclaimer] = useState<string | null>(null);

  async function send(text: string) {
    if (!canSend(text, sending)) return;
    setSending(true);
    setError(null);
    try {
      const response = await api.agentChat(text.trim());
      setMessages((prev) => appendExchange(prev, text, response));
      setDisclaimer(response.disclaimer);
      setDraft("");
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "The assistant could not answer.",
      );
    } finally {
      setSending(false);
    }
  }

  return (
    <section className="chat-panel" aria-label="Ask StayValid assistant">
      <div className="section-heading">
        <h2>Ask about your dates</h2>
        {messages.length > 0 && (
          <button
            type="button"
            className="link"
            onClick={() => setMessages([])}
          >
            Clear conversation
          </button>
        )}
      </div>
      <p className="hint">
        Answers are computed from your tracked dates — the assistant never
        does the date math itself, and it refuses document numbers. Please
        don't share passport, SEVIS, or other document numbers here. This
        conversation is not saved.
      </p>

      {messages.length === 0 && (
        <div className="chat-starters">
          {STARTER_QUESTIONS.map((question) => (
            <button
              key={question}
              type="button"
              className="starter-chip"
              disabled={sending}
              onClick={() => send(question)}
            >
              {question}
            </button>
          ))}
        </div>
      )}

      {messages.length > 0 && (
        <div className="chat-log" aria-live="polite">
          {messages.map((message, index) => (
            <div key={index} className={`chat-message chat-${message.role}`}>
              <p className="chat-text">{message.text}</p>
              {message.role === "assistant" &&
                guardrailLabel(message.guardrail) && (
                  <p className="chat-guardrail">
                    {guardrailLabel(message.guardrail)}
                  </p>
                )}
              {message.role === "assistant" &&
                message.toolsUsed &&
                message.toolsUsed.length > 0 && (
                  <p className="chat-tools">
                    Checked with: {message.toolsUsed.join(", ")}
                  </p>
                )}
            </div>
          ))}
        </div>
      )}

      <form
        onSubmit={(event) => {
          event.preventDefault();
          void send(draft);
        }}
      >
        <label>
          Your question
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            maxLength={MAX_MESSAGE_LENGTH}
            rows={2}
            placeholder="e.g. Will my travel signature still be valid on March 15, 2027?"
          />
        </label>
        {error && <p className="error" role="alert">{error}</p>}
        <div className="form-actions">
          <button type="submit" disabled={!canSend(draft, sending)}>
            {sending ? "Checking…" : "Ask"}
          </button>
        </div>
      </form>

      <p className="disclaimer">
        {disclaimer ??
          "General information only, not legal or immigration advice — confirm your situation with your DSO."}
      </p>
    </section>
  );
}
