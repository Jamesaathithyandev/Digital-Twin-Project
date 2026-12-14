import React, { useEffect, useState } from 'react';
import './AssistantPage.css';

const DEFAULT_PROMPTS = [
  'Why was this machine flagged?',
  'Which SOP supports that recommendation?',
  'What happened after the last intervention?',
];

export function AssistantPage({
  apiBaseUrl = '',
  sessionToken = '',
  selectedMachineId = '',
  selectedJobId = null,
  machines = [],
  onSelectMachine,
}) {
  const [question, setQuestion] = useState(DEFAULT_PROMPTS[0]);
  const [useModel, setUseModel] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [history, setHistory] = useState([]);
  const [openedCitation, setOpenedCitation] = useState(null);

  const activeMachineId = selectedMachineId || machines[0]?.machine_id || '';
  const activeMachine = machines.find((m) => m.machine_id === activeMachineId) || null;

  useEffect(() => {
    setHistory([]);
    setError(null);
    setOpenedCitation(null);
  }, [activeMachineId, sessionToken]);

  const askQuestion = async (textOverride) => {
    const q = (textOverride ?? question).trim();
    if (!q || !activeMachineId) return;
    setQuestion(q);
    setLoading(true);
    setError(null);
    try {
      const resp = await fetch(`${apiBaseUrl}/v1/assistant/ask`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(sessionToken ? { Authorization: `Bearer ${sessionToken}` } : {}),
        },
        body: JSON.stringify({
          machine_id: activeMachineId,
          question: q,
          job_id: selectedJobId || undefined,
          use_model: useModel,
        }),
      });
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        setError(data.error || 'Unable to query machine assistant.');
        return;
      }
      setHistory((prev) => [{ ...data, askedAt: new Date().toISOString() }, ...prev]);
    } catch {
      setError('Network error communicating with grounded assistant.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <section className="assistant-page" data-testid="assistant-page" aria-label="Ask about this machine">
      <header className="assistant-header">
        <div>
          <h2>Ask about this machine</h2>
          <p>
            Answers come strictly from {activeMachine?.display_name || activeMachineId || 'this machine'}’s authorized
            telemetry, investigations, scoped manuals, and intervention records. If records are missing, the assistant
            will say so.
          </p>
        </div>
        {machines.length > 0 && (
          <div className="assistant-context-picker">
            <label htmlFor="assistant-machine-select">Machine context</label>
            <select
              id="assistant-machine-select"
              data-testid="assistant-machine-select"
              value={activeMachineId}
              onChange={(e) => onSelectMachine && onSelectMachine(e.target.value)}
            >
              {machines.map((m) => (
                <option key={m.machine_id} value={m.machine_id}>
                  {m.display_name}
                </option>
              ))}
            </select>
          </div>
        )}
      </header>

      <div className="assistant-prompt-bar" role="group" aria-label="Suggested maintenance questions">
        {DEFAULT_PROMPTS.map((p, idx) => (
          <button
            key={p}
            type="button"
            className="assistant-chip"
            data-testid={`assistant-preset-${idx}`}
            disabled={loading || !activeMachineId}
            onClick={() => askQuestion(p)}
          >
            {p}
          </button>
        ))}
      </div>

      <form
        className="assistant-form"
        onSubmit={(e) => {
          e.preventDefault();
          askQuestion();
        }}
      >
        <input
          type="text"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask why an alert fired, which SOP applies, or what a past repair did..."
          aria-label="Ask a maintenance question"
          data-testid="assistant-input"
        />
        <label className="assistant-model-toggle">
          <input
            type="checkbox"
            checked={useModel}
            onChange={(e) => setUseModel(e.target.checked)}
            data-testid="assistant-use-qwen"
          />
          <span>Polish with local Qwen</span>
        </label>
        <button
          type="submit"
          className="assistant-submit-btn"
          disabled={loading || !question.trim() || !activeMachineId}
          data-testid="assistant-submit"
        >
          {loading ? 'Checking records…' : 'Ask assistant'}
        </button>
      </form>

      {error && (
        <div className="assistant-error" role="alert" data-testid="assistant-error">
          {error}
        </div>
      )}

      {!activeMachineId && (
        <div className="assistant-empty">Select a connected machine from the Factory screen first.</div>
      )}

      {history.length === 0 && activeMachineId && (
        <div className="assistant-empty" data-testid="assistant-empty">
          Click one of the common questions above or ask your own question about <strong>{activeMachine?.display_name || activeMachineId}</strong>.
        </div>
      )}

      <div className="assistant-thread" data-testid="assistant-responses">
        {history.map((item, idx) => (
          <article key={`${item.askedAt}-${idx}`} className="assistant-card" data-testid={`assistant-answer-${idx}`}>
            <div className="assistant-card-head">
              <strong>{item.question}</strong>
              <span
                className={`assistant-badge ${item.insufficient_records ? 'is-insufficient' : 'is-grounded'}`}
                data-testid={`assistant-grounding-${idx}`}
              >
                {item.insufficient_records ? '⚠ Insufficient records' : '✓ Grounded in records'}
              </span>
            </div>
            <p className="assistant-answer-text" data-testid={`assistant-answer-text-${idx}`}>
              {item.answer}
            </p>
            {item.citations && item.citations.length > 0 && (
              <div className="assistant-citations">
                <span className="assistant-cit-label">Sources used:</span>
                {item.citations.map((cit) => (
                  <button
                    key={cit.citation_id}
                    type="button"
                    className="assistant-cit-btn"
                    onClick={() => setOpenedCitation(cit)}
                    data-testid={`assistant-cit-${cit.citation_id}`}
                  >
                    {cit.citation_id}: {cit.title}
                    {cit.version ? ` v${cit.version}` : ''}
                  </button>
                ))}
              </div>
            )}
            <details className="assistant-tech-details">
              <summary>Technical details</summary>
              <p>
                Machine: <code>{item.machine_id}</code> · Investigation: <code>{item.job_id || 'latest'}</code> · Mode:{' '}
                <code>{item.synthesized_by}</code>
              </p>
              {item.limitations?.length > 0 && (
                <ul>
                  {item.limitations.map((l, i) => (
                    <li key={i}>{l}</li>
                  ))}
                </ul>
              )}
            </details>
          </article>
        ))}
      </div>

      {openedCitation && (
        <aside className="assistant-cit-drawer" data-testid="assistant-citation-detail" aria-label="Selected source excerpt">
          <header>
            <strong>
              {openedCitation.title} {openedCitation.version ? `(v${openedCitation.version})` : ''}
            </strong>
            <button type="button" onClick={() => setOpenedCitation(null)}>
              Close
            </button>
          </header>
          <p className="assistant-cit-meta">
            Ref: <code>{openedCitation.source_ref}</code> · Type: {openedCitation.source_type}
            {openedCitation.locator ? ` · Locator: ${openedCitation.locator}` : ''}
          </p>
          <blockquote>{openedCitation.excerpt}</blockquote>
        </aside>
      )}
    </section>
  );
}
export default AssistantPage;
