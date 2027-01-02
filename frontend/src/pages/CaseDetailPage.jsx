import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";

import { useCaseDetail } from "../hooks/useCaseDetail";
import { useAuthContext } from "../hooks/AuthContext";
import { adminApi } from "../api/admin";

import CaseTimeline from "../components/CaseTimeline";
import NoteForm from "../components/NoteForm";

// BLOCK 1: Display helpers

function formatLabel(value) {
  return value ? value.replaceAll("_", " ") : "—";
}

function formatAmount(value) {
  if (value == null) return "—";

  return Number(value).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

// BLOCK 2: Role-aware status transitions

function getAllowedTransitions(status, role) {
  const canResolve = ["ADMIN", "MANAGER", "REVIEWER"].includes(role);

  const canOverride = ["ADMIN", "MANAGER"].includes(role);

  switch (status) {
    case "OPEN":
      return ["INVESTIGATING"];

    case "INVESTIGATING":
      return canResolve
        ? ["RESOLVED_MATCHED", "RESOLVED_ACCEPTED", "ESCALATED"]
        : ["ESCALATED"];

    case "ESCALATED":
      return canOverride
        ? ["INVESTIGATING", "RESOLVED_MATCHED", "RESOLVED_ACCEPTED"]
        : ["INVESTIGATING"];

    default:
      return [];
  }
}

// BLOCK 3: Reusable information field

function DetailField({ label, value }) {
  return (
    <div style={{ padding: "8px 0" }}>
      <span
        style={{
          fontSize: "13px",
          opacity: 0.75,
        }}
      >
        {label}
      </span>

      <div
        style={{
          fontWeight: 600,
          marginTop: "4px",
        }}
      >
        {value ?? "—"}
      </div>
    </div>
  );
}

// BLOCK 4: Workflow update form

function CaseUpdateForm({
  caseDetail,
  users,
  role,
  saving,
  disabled,
  onSubmit,
}) {
  // BLOCK 5: Form state

  const [status, setStatus] = useState(caseDetail.status);

  const [ownerId, setOwnerId] = useState(
    caseDetail.ownerId == null ? "" : String(caseDetail.ownerId),
  );

  const [note, setNote] = useState("");

  const [validationError, setValidationError] = useState("");

  const allowedTransitions = getAllowedTransitions(caseDetail.status, role);

  const originalOwnerId =
    caseDetail.ownerId == null ? "" : String(caseDetail.ownerId);

  const statusChanged = status !== caseDetail.status;

  const ownerChanged = ownerId !== originalOwnerId;

  const requiresNote = statusChanged && caseDetail.status !== "OPEN";

  const isDisabled = disabled || saving;

  // BLOCK 6: Validate workflow update

  async function handleSubmit(event) {
    event.preventDefault();

    if (isDisabled) return;

    setValidationError("");

    if (!statusChanged && !ownerChanged) {
      setValidationError("Change the status or owner before saving.");
      return;
    }

    if (statusChanged && !allowedTransitions.includes(status)) {
      setValidationError("This status transition is not permitted.");
      return;
    }

    if (status === "INVESTIGATING" && !ownerId) {
      setValidationError("Assign an owner before investigating.");
      return;
    }

    if (ownerChanged && !ownerId) {
      setValidationError("Select a valid owner.");
      return;
    }

    const cleanNote = note.trim();

    if (requiresNote && !cleanNote) {
      setValidationError("A note is required for this transition.");
      return;
    }

    if (cleanNote.length > 500) {
      setValidationError("Note cannot exceed 500 characters.");
      return;
    }

    // BLOCK 7: Build canonical PATCH payload

    const changes = {};

    if (statusChanged) {
      changes.status = status;
    }

    if (ownerChanged) {
      changes.ownerId = Number(ownerId);
    }

    if (cleanNote) {
      changes.note = cleanNote;
    }

    // The hook adds the current version.

    const success = await onSubmit(changes);

    if (success) {
      setNote("");
    }
  }

  // BLOCK 8: Workflow controls

  return (
    <section
      style={{
        border: "1px solid #64748b",
        borderRadius: "10px",
        padding: "20px",
        margin: "24px 0",
      }}
    >
      <h2>Update Case</h2>

      <p>Current version: {caseDetail.version}</p>

      <form onSubmit={handleSubmit}>
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "20px",
          }}
        >
          {/* BLOCK 9: Status selector */}

          <label>
            Status
            <br />
            <select
              value={status}
              disabled={isDisabled || allowedTransitions.length === 0}
              onChange={(event) => {
                setStatus(event.target.value);
                setValidationError("");
              }}
            >
              <option value={caseDetail.status}>
                {formatLabel(caseDetail.status)}
              </option>

              {allowedTransitions.map((item) => (
                <option key={item} value={item}>
                  {formatLabel(item)}
                </option>
              ))}
            </select>
          </label>

          {/* BLOCK 10: Owner selector */}

          <label>
            Assigned owner
            <br />
            <select
              value={ownerId}
              disabled={isDisabled}
              onChange={(event) => {
                setOwnerId(event.target.value);
                setValidationError("");
              }}
            >
              <option value="" disabled={Boolean(originalOwnerId)}>
                Unassigned
              </option>

              {originalOwnerId &&
                !users.some((user) => String(user.id) === originalOwnerId) && (
                  <option value={originalOwnerId}>
                    User #{originalOwnerId}
                  </option>
                )}

              {users.map((user) => (
                <option key={user.id} value={user.id}>
                  {user.email} ({user.role})
                </option>
              ))}
            </select>
          </label>
        </div>

        {/* BLOCK 11: Transition note */}

        <label
          htmlFor="transition-note"
          style={{
            display: "block",
            marginTop: "16px",
          }}
        >
          Change note
          {requiresNote ? " (required)" : " (optional)"}
        </label>

        <textarea
          id="transition-note"
          value={note}
          maxLength={500}
          rows={4}
          disabled={isDisabled}
          onChange={(event) => {
            setNote(event.target.value);
            setValidationError("");
          }}
          placeholder="Explain the reason for this change..."
          style={{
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

        <button
          type="submit"
          disabled={isDisabled || (!statusChanged && !ownerChanged)}
        >
          {saving ? "Saving..." : "Save Changes"}
        </button>
      </form>
    </section>
  );
}

// BLOCK 12: Main case detail page

function CaseDetailContent({ caseId }) {
  const { role } = useAuthContext();

  const [users, setUsers] = useState([]);
  const [lookupError, setLookupError] = useState("");

  // BLOCK 13: Case management hook

  const {
    caseDetail,
    loading,
    error,
    saving,
    actionError,
    conflict,
    updateCase,
    addNote,
    reloadLatest,
  } = useCaseDetail(caseId);

  // BLOCK 14: Fetch active assignee options

  useEffect(() => {
    let active = true;

    adminApi
      .getUserOptions()
      .then((data) => {
        if (active) {
          setUsers(data);
        }
      })
      .catch((err) => {
        if (active) {
          setLookupError(err.message || "Unable to load assignee options.");
        }
      });

    return () => {
      active = false;
    };
  }, []);

  // BLOCK 15: Loading and error states

  if (loading) {
    return (
      <section>
        <Link to="/worklist">Back to Worklist</Link>

        <p role="status">Loading case details...</p>
      </section>
    );
  }

  if (error || !caseDetail) {
    return (
      <section>
        <Link to="/worklist">Back to Worklist</Link>

        <h1>Case Details</h1>

        <p role="alert">{error?.message || "Case not available."}</p>

        <button type="button" onClick={reloadLatest}>
          Retry
        </button>
      </section>
    );
  }

  // BLOCK 16: Owner and closure proposal lookup

  const owner = users.find(
    (user) => String(user.id) === String(caseDetail.ownerId),
  );

  const ownerLabel =
    caseDetail.ownerId == null
      ? "Unassigned"
      : owner?.email || `User #${caseDetail.ownerId}`;

  const closureProposed = caseDetail.events.some(
    (event) => event.eventType === "CLOSURE_PROPOSED",
  );

  const resolved = ["RESOLVED_MATCHED", "RESOLVED_ACCEPTED"].includes(
    caseDetail.status,
  );

  // BLOCK 17: Main page layout

  return (
    <section className="case-detail-page">
      <Link to="/worklist">Back to Worklist</Link>

      <header style={{ margin: "20px 0" }}>
        <h1>Case #{caseDetail.caseId}</h1>

        <p>
          {caseDetail.vendor} / {caseDetail.invoice}
        </p>

        <strong>{formatLabel(caseDetail.status)}</strong>
      </header>

      {/* BLOCK 18: Optimistic locking conflict */}

      {conflict && (
        <section
          role="alert"
          style={{
            border: "2px solid #d97706",
            borderRadius: "8px",
            padding: "16px",
            marginBottom: "20px",
          }}
        >
          <h2>409 Conflict</h2>

          <p>
            This case was modified by another user. Your changes were not saved.
          </p>

          <p>Reload the latest version before making another update.</p>

          <button type="button" onClick={reloadLatest} disabled={saving}>
            Reload Latest
          </button>
        </section>
      )}

      {!conflict && actionError && (
        <p role="alert" style={{ color: "#dc2626" }}>
          {actionError.message}
        </p>
      )}

      {lookupError && <p role="status">{lookupError}</p>}

      {/* BLOCK 19: Carry-over closure proposal */}

      {closureProposed && !resolved && (
        <section
          role="status"
          style={{
            borderLeft: "4px solid #d97706",
            padding: "12px 16px",
            marginBottom: "20px",
          }}
        >
          <strong>CLOSURE PROPOSED</strong>

          <p>
            A potential match was identified in a later reconciliation period.
            Review the evidence and explicitly resolve the case if appropriate.
          </p>

          <p>The case has not been automatically closed.</p>
        </section>
      )}

      {/* BLOCK 20: Case information */}

      <section
        style={{
          border: "1px solid #64748b",
          borderRadius: "10px",
          padding: "20px",
        }}
      >
        <h2>Exception Summary</h2>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
            gap: "16px",
          }}
        >
          <DetailField label="Client ID" value={caseDetail.clientId} />

          <DetailField label="First period" value={caseDetail.firstPeriod} />

          <DetailField
            label="Exception value"
            value={formatAmount(caseDetail.valueAmount)}
          />

          <DetailField label="Cause" value={formatLabel(caseDetail.cause)} />

          <DetailField label="Status" value={formatLabel(caseDetail.status)} />

          <DetailField label="Assigned owner" value={ownerLabel} />

          <DetailField label="Age" value={`${caseDetail.ageDays} days`} />

          <DetailField label="Due date" value={caseDetail.dueDate} />

          <DetailField
            label="Priority score"
            value={formatAmount(caseDetail.priorityScore)}
          />

          <DetailField label="Version" value={caseDetail.version} />
        </div>

        {/* BLOCK 21: Investigation guidance */}

        <h3>Recommended Next Step</h3>
        <p>{caseDetail.nextStep}</p>

        <h3>Explanation</h3>
        <p>{caseDetail.explanation}</p>
      </section>

      {/* BLOCK 22: Original source record */}

      {caseDetail.record && (
        <section
          style={{
            border: "1px solid #64748b",
            borderRadius: "10px",
            padding: "20px",
            marginTop: "24px",
          }}
        >
          <h2>Original Source Record</h2>

          <div
            style={{
              display: "grid",
              gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))",
              gap: "16px",
            }}
          >
            <DetailField label="Record ID" value={caseDetail.record.id} />

            <DetailField label="Vendor" value={caseDetail.record.vendor} />

            <DetailField label="Invoice" value={caseDetail.record.invoice} />

            <DetailField label="Invoice date" value={caseDetail.record.date} />

            <DetailField
              label="Original amount"
              value={formatAmount(caseDetail.record.amount)}
            />
          </div>
        </section>
      )}

      {/* BLOCK 23: Workflow update form */}

      <CaseUpdateForm
        key={`${caseDetail.caseId}:${caseDetail.version}`}
        caseDetail={caseDetail}
        users={users}
        role={role}
        saving={saving}
        disabled={conflict}
        onSubmit={updateCase}
      />

      {/* BLOCK 24: Manual audit notes */}

      <NoteForm onSubmit={addNote} saving={saving} disabled={conflict} />

      {/* BLOCK 25: Append-only audit timeline */}

      <CaseTimeline events={caseDetail.events} users={users} />
    </section>
  );
}

// BLOCK 26: Route parameter boundary

export default function CaseDetailPage() {
  const { id } = useParams();

  return <CaseDetailContent key={id} caseId={id} />;
}
