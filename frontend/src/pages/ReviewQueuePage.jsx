import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";

import apiClient from "../api/client";
import { clientsApi } from "../api/clients";
import AiCopilotCard from "../components/AiCopilotCard";

// BLOCK 1: Display helpers

function formatAmount(value) {
  if (value == null) return "-";

  return Number(value).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function formatScore(score) {
  if (score == null) return "Not available";

  return `${(Number(score) * 100).toFixed(2)}%`;
}

// BLOCK 1A: Safely parse matching signals

function parseSignals(signals) {
  if (!signals) {
    return {};
  }

  if (typeof signals === "string") {
    try {
      const parsed = JSON.parse(signals);

      return parsed && typeof parsed === "object" ? parsed : {};
    } catch {
      return {};
    }
  }

  return typeof signals === "object" ? signals : {};
}

// BLOCK 1B: Read backend contradiction evidence

function getContradictionEvidence(pair) {
  const signals = parseSignals(pair.signals);

  const featureSignals = parseSignals(signals.featureSignals);

  const contradictionTriggered =
    signals.contradictionTriggered === true ||
    featureSignals.contradictionTriggered === true;

  const reasons = typeof pair.reasons === "string" ? pair.reasons : "";

  const hasWarning = reasons.toUpperCase().includes("CONTRADICTION_WARNING");

  const contradictionReason =
    featureSignals.contradictionReason || signals.contradictionReason || "";

  return {
    triggered: contradictionTriggered || hasWarning,
    reason: typeof contradictionReason === "string" ? contradictionReason : "",
  };
}

// BLOCK 1C: Contradiction warning banner

function ContradictionWarning({ pair }) {
  const contradiction = getContradictionEvidence(pair);

  if (!contradiction.triggered) {
    return null;
  }

  return (
    <section
      role="alert"
      style={{
        border: "1px solid #d97706",
        borderLeft: "5px solid #d97706",
        borderRadius: "8px",
        backgroundColor: "#d9770614",
        padding: "16px",
        margin: "20px 0",
      }}
    >
      <h3
        style={{
          color: "#d97706",
          marginTop: 0,
        }}
      >
        CONTRADICTION WARNING
      </h3>

      <p>
        {contradiction.reason ||
          "The backend contradiction guardrail has flagged this pair for manual review."}
      </p>

      <p style={{ fontSize: "13px" }}>
        High model confidence does not override contradictory evidence. Inspect
        both records before accepting or rejecting this match.
      </p>
    </section>
  );
}

// BLOCK 2: Original invoice evidence

function RecordCard({ title, record }) {
  return (
    <article
      style={{
        border: "1px solid #64748b",
        borderRadius: "8px",
        padding: "16px",
      }}
    >
      <h3>{title}</h3>

      {!record ? (
        <p>No corresponding record available.</p>
      ) : (
        <dl>
          <dt>Record ID</dt>
          <dd>{record.id}</dd>

          <dt>Vendor</dt>
          <dd>{record.vendor}</dd>

          <dt>Invoice</dt>
          <dd>{record.invoice}</dd>

          <dt>Invoice date</dt>
          <dd>{record.date}</dd>

          <dt>Amount</dt>
          <dd>
            <strong>{formatAmount(record.amount)}</strong>
          </dd>
        </dl>
      )}
    </article>
  );
}

// BLOCK 3: Individual review pair

function ReviewPair({ pair, saving, onDecision }) {
  const [note, setNote] = useState("");

  const [validationError, setValidationError] = useState("");

  // BLOCK 4: Validate decision

  async function handleDecision(decision) {
    if (saving) return;

    const cleanNote = note.trim();

    if (cleanNote.length > 500) {
      setValidationError("Decision note cannot exceed 500 characters.");
      return;
    }

    setValidationError("");

    const success = await onDecision(pair.pairId, decision, cleanNote);

    if (success) {
      setNote("");
    }
  }

  // BLOCK 5: Apply Copilot suggestion

  function handleApplyNote(suggestedNote) {
    if (saving) return;

    if (suggestedNote.length > 500) {
      setValidationError(
        "The suggested note exceeds 500 characters. Edit it before submitting.",
      );
    } else {
      setValidationError("");
    }

    setNote(suggestedNote);
  }

  // BLOCK 6: Pair evidence layout

  return (
    <article
      style={{
        border: "1px solid #64748b",
        borderRadius: "12px",
        padding: "20px",
        margin: "24px 0",
      }}
    >
      <header>
        <h2>Pair #{pair.pairId}</h2>

        <strong style={{ color: "#d97706" }}>{pair.zone}</strong>

        <p>Match confidence: {formatScore(pair.score)}</p>

        <p>Model: {pair.modelVersion || "-"}</p>
      </header>

      {/* BLOCK 6A: Contradiction guardrail warning */}

      <ContradictionWarning pair={pair} />

      {/* BLOCK 7: Books versus supplier records */}

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(240px, 1fr))",
          gap: "16px",
        }}
      >
        <RecordCard title="Books Record" record={pair.booksRecord} />

        <RecordCard title="Supplier Record" record={pair.supplierRecord} />
      </div>

      {/* BLOCK 8: Matching explanation */}

      <section style={{ marginTop: "20px" }}>
        <h3>Matching Reasons</h3>

        <p>{pair.reasons || "No reasons available."}</p>

        {pair.signals && (
          <details>
            <summary>View matching evidence</summary>

            <pre
              style={{
                whiteSpace: "pre-wrap",
                overflowWrap: "anywhere",
                fontSize: "13px",
              }}
            >
              {typeof pair.signals === "string"
                ? pair.signals
                : JSON.stringify(pair.signals, null, 2)}
            </pre>
          </details>
        )}
      </section>

      {/* BLOCK 9: Existing AI Copilot integration */}

      <section style={{ margin: "24px 0" }}>
        <AiCopilotCard
          payload={{ pairId: pair.pairId }}
          title="AI Reconciliation Copilot"
          onApplyNote={handleApplyNote}
        />
      </section>

      {/* BLOCK 10: Decision note */}

      <label htmlFor={`decision-note-${pair.pairId}`}>
        Decision note (optional)
      </label>

      <textarea
        id={`decision-note-${pair.pairId}`}
        value={note}
        rows={4}
        maxLength={500}
        disabled={saving}
        onChange={(event) => {
          setNote(event.target.value);
          setValidationError("");
        }}
        placeholder="Explain your review decision..."
        style={{
          display: "block",
          width: "100%",
          boxSizing: "border-box",
          padding: "12px",
          marginTop: "8px",
          resize: "vertical",
        }}
      />

      <p style={{ fontSize: "12px" }}>{note.length} / 500 characters</p>

      {validationError && (
        <p role="alert" style={{ color: "#dc2626" }}>
          {validationError}
        </p>
      )}

      {/* BLOCK 11: Decision controls */}

      <div
        style={{
          display: "flex",
          flexWrap: "wrap",
          gap: "12px",
        }}
      >
        <button
          type="button"
          disabled={saving || note.length > 500}
          onClick={() => handleDecision("ACCEPT")}
        >
          {saving ? "Processing..." : "Accept Match"}
        </button>

        <button
          type="button"
          disabled={saving || note.length > 500}
          onClick={() => handleDecision("REJECT")}
          style={{ color: "#dc2626" }}
        >
          Reject Match
        </button>
      </div>

      <p style={{ fontSize: "13px" }}>
        Rejecting a pair sends it to the exception workflow for further
        investigation.
      </p>
    </article>
  );
}

// BLOCK 12: Review pairs for a selected run

function ReviewRun({ runId, onBusyChange }) {
  const [result, setResult] = useState({
    pairs: [],
    error: null,
    requestVersion: -1,
  });

  const [refreshVersion, setRefreshVersion] = useState(0);

  const [savingPairId, setSavingPairId] = useState(null);

  const [decisionError, setDecisionError] = useState("");

  const [message, setMessage] = useState("");

  const mutationLock = useRef(false);

  // BLOCK 13: Fetch REVIEW pairs

  useEffect(() => {
    let active = true;

    apiClient
      .get(`/api/reconciliations/${runId}/pairs`, {
        params: {
          zone: "REVIEW",
        },
      })
      .then((response) => {
        if (active) {
          setResult({
            pairs: response.data,
            error: null,
            requestVersion: refreshVersion,
          });
        }
      })
      .catch((error) => {
        if (active) {
          setResult({
            pairs: [],
            error,
            requestVersion: refreshVersion,
          });
        }
      });

    return () => {
      active = false;
    };
  }, [runId, refreshVersion]);

  const loading = result.requestVersion !== refreshVersion;

  const saving = savingPairId !== null;

  // BLOCK 14: Submit manual pair decision

  async function submitDecision(pairId, decision, note) {
    if (mutationLock.current || loading) {
      return false;
    }

    mutationLock.current = true;

    setSavingPairId(pairId);
    onBusyChange(true);
    setDecisionError("");
    setMessage("");

    try {
      const payload = { decision };

      if (note) {
        payload.note = note;
      }

      await apiClient.post(`/api/pairs/${pairId}/decision`, payload);

      // BLOCK 15: Remove successfully reviewed pair

      setResult((previous) => ({
        ...previous,
        pairs: previous.pairs.filter((pair) => pair.pairId !== pairId),
      }));

      setMessage(
        decision === "ACCEPT"
          ? `Pair #${pairId} accepted successfully.`
          : `Pair #${pairId} rejected successfully. Check the Worklist for resulting exceptions.`,
      );

      return true;
    } catch (error) {
      setDecisionError(error.message || "Unable to submit decision.");

      return false;
    } finally {
      mutationLock.current = false;

      setSavingPairId(null);
      onBusyChange(false);
    }
  }

  // BLOCK 16: Refresh review queue

  function refreshQueue() {
    if (mutationLock.current) return;

    setDecisionError("");
    setMessage("");

    setRefreshVersion((previous) => previous + 1);
  }

  // BLOCK 17: Queue rendering

  return (
    <section>
      <button type="button" disabled={loading || saving} onClick={refreshQueue}>
        Refresh Queue
      </button>

      {message && (
        <div role="status">
          <p>{message}</p>

          <Link to="/worklist">Open Exception Worklist</Link>
        </div>
      )}

      {decisionError && (
        <p role="alert" style={{ color: "#dc2626" }}>
          {decisionError}
        </p>
      )}

      {loading ? (
        <p role="status">Loading review pairs...</p>
      ) : result.error ? (
        <div role="alert">
          <p>{result.error.message || "Unable to load review pairs."}</p>

          <button type="button" onClick={refreshQueue}>
            Retry
          </button>
        </div>
      ) : (
        <>
          <h2>Pending review: {result.pairs.length}</h2>

          {result.pairs.length === 0 ? (
            <p>No pairs require manual review for this reconciliation.</p>
          ) : (
            result.pairs.map((pair) => (
              <ReviewPair
                key={pair.pairId}
                pair={pair}
                saving={saving}
                onDecision={submitDecision}
              />
            ))
          )}
        </>
      )}
    </section>
  );
}

// BLOCK 18: Reconciliation run selection

function RunSelector({ clientId, onBusyChange, busy }) {
  const [result, setResult] = useState({
    runs: [],
    loading: true,
    error: null,
  });

  const [runId, setRunId] = useState("");

  const [retryVersion, setRetryVersion] = useState(0);

  // BLOCK 19: Fetch reconciliation runs

  useEffect(() => {
    let active = true;

    apiClient
      .get("/api/reconciliations", {
        params: clientId ? { clientId } : {},
      })
      .then((response) => {
        if (active) {
          setResult({
            runs: response.data,
            loading: false,
            error: null,
          });
        }
      })
      .catch((error) => {
        if (active) {
          setResult({
            runs: [],
            loading: false,
            error,
          });
        }
      });

    return () => {
      active = false;
    };
  }, [clientId, retryVersion]);

  // BLOCK 20: Run selection states

  if (result.loading) {
    return <p>Loading reconciliation runs...</p>;
  }

  if (result.error) {
    return (
      <div role="alert">
        <p>{result.error.message}</p>

        <button
          type="button"
          onClick={() => {
            setResult({
              runs: [],
              loading: true,
              error: null,
            });

            setRetryVersion((previous) => previous + 1);
          }}
        >
          Retry
        </button>
      </div>
    );
  }

  return (
    <section style={{ marginTop: "16px" }}>
      <label>
        Reconciliation run
        <br />
        <select
          value={runId}
          disabled={busy}
          onChange={(event) => setRunId(event.target.value)}
        >
          <option value="">Select reconciliation</option>

          {result.runs.map((run) => (
            <option key={run.reconciliationId} value={run.reconciliationId}>
              #{run.reconciliationId}
              {" - "}
              {run.clientName}
              {" - "}
              {run.period}
              {" - "}
              {run.mode}
            </option>
          ))}
        </select>
      </label>

      {result.runs.length === 0 && <p>No reconciliation runs available.</p>}

      {/* BLOCK 21: Selected run review queue */}

      {runId ? (
        <ReviewRun key={runId} runId={runId} onBusyChange={onBusyChange} />
      ) : (
        <p>Select a reconciliation run to review its pairs.</p>
      )}
    </section>
  );
}

// BLOCK 22: Main Review Queue page

export default function ReviewQueuePage() {
  const [clients, setClients] = useState([]);
  const [clientId, setClientId] = useState("");

  const [clientError, setClientError] = useState("");

  const [busy, setBusy] = useState(false);

  // BLOCK 23: Load available clients

  useEffect(() => {
    let active = true;

    clientsApi
      .getAll()
      .then((data) => {
        if (active) {
          setClients(data);
        }
      })
      .catch((error) => {
        if (active) {
          setClientError(error.message || "Unable to load clients.");
        }
      });

    return () => {
      active = false;
    };
  }, []);

  // BLOCK 24: Main page layout

  return (
    <section className="review-queue-page">
      <header>
        <h1>Review Queue</h1>

        <p>
          Evaluate uncertain reconciliation matches and record human review
          decisions.
        </p>

        <Link to="/worklist">Exception Worklist</Link>
      </header>

      {clientError && <p role="alert">{clientError}</p>}

      <section style={{ marginTop: "24px" }}>
        <label>
          Client
          <br />
          <select
            value={clientId}
            disabled={busy}
            onChange={(event) => setClientId(event.target.value)}
          >
            <option value="">All clients</option>

            {clients.map((client) => (
              <option key={client.id} value={client.id}>
                {client.name}
              </option>
            ))}
          </select>
        </label>

        <RunSelector
          key={clientId}
          clientId={clientId}
          onBusyChange={setBusy}
          busy={busy}
        />
      </section>
    </section>
  );
}
