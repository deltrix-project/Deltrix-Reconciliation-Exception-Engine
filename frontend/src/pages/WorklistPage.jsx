import { useEffect, useState } from "react";
import { Link } from "react-router-dom";

import { useCases } from "../hooks/useCases";
import { clientsApi } from "../api/clients";
import { adminApi } from "../api/admin";

// BLOCK 1: Canonical filter options

const STATUSES = [
  "OPEN",
  "INVESTIGATING",
  "RESOLVED_MATCHED",
  "RESOLVED_ACCEPTED",
  "ESCALATED",
];

const CAUSES = [
  "FORMAT",
  "ROUNDING",
  "ID_TYPO",
  "MISSING_IN_SUPPLIER_DATA",
  "MISSING_IN_BOOKS",
  "AMOUNT_GAP",
  "DUPLICATE",
  "TIMING",
  "UNKNOWN",
];

// BLOCK 2: Display helpers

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

function isResolved(status) {
  return status === "RESOLVED_MATCHED" || status === "RESOLVED_ACCEPTED";
}

// BLOCK 3: SLA classification

function getSla(caseItem) {
  if (isResolved(caseItem.status)) {
    return {
      type: "RESOLVED",
      label: "Resolved",
      color: "#16a34a",
    };
  }

  if (!caseItem.dueDate) {
    return {
      type: "NO_DEADLINE",
      label: "No deadline",
      color: "#64748b",
    };
  }

  const now = new Date();

  const today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());

  const [year, month, day] = caseItem.dueDate.split("-").map(Number);

  const deadline = Date.UTC(year, month - 1, day);

  const days = Math.round((deadline - today) / 86400000);

  if (days < 0) {
    return {
      type: "OVERDUE",
      label: `Overdue by ${Math.abs(days)}d`,
      color: "#dc2626",
    };
  }

  if (days <= 3) {
    return {
      type: "DUE_SOON",
      label: days === 0 ? "Due today" : `Due in ${days}d`,
      color: "#d97706",
    };
  }

  return {
    type: "ON_TRACK",
    label: `Due in ${days}d`,
    color: "#16a34a",
  };
}

// BLOCK 4: Worklist page component

export default function WorklistPage() {
  // BLOCK 5: Filter state

  const [status, setStatus] = useState("");
  const [sort, setSort] = useState("priority");
  const [clientId, setClientId] = useState("");
  const [cause, setCause] = useState("");
  const [sla, setSla] = useState("");

  // BLOCK 6: Supporting lookup data

  const [clients, setClients] = useState([]);
  const [users, setUsers] = useState([]);
  const [lookupError, setLookupError] = useState("");

  // BLOCK 7: Fetch live case data

  const { cases, loading, error, refresh } = useCases({
    status,
    sort,
    clientId,
  });

  // BLOCK 8: Fetch clients and active users

  useEffect(() => {
    let active = true;

    Promise.allSettled([clientsApi.getAll(), adminApi.getUserOptions()]).then(
      ([clientResult, userResult]) => {
        if (!active) return;

        if (clientResult.status === "fulfilled") {
          setClients(clientResult.value);
        }

        if (userResult.status === "fulfilled") {
          setUsers(userResult.value);
        }

        if (
          clientResult.status === "rejected" ||
          userResult.status === "rejected"
        ) {
          setLookupError(
            "Some client or assignee information could not be loaded.",
          );
        }
      },
    );

    return () => {
      active = false;
    };
  }, []);

  // BLOCK 9: Client-side cause and SLA filters

  const visibleCases = cases.filter((caseItem) => {
    if (cause && caseItem.cause !== cause) {
      return false;
    }

    if (sla && getSla(caseItem).type !== sla) {
      return false;
    }

    return true;
  });

  // BLOCK 10: Worklist summary

  const openCount = visibleCases.filter(
    (item) => item.status === "OPEN",
  ).length;

  const investigatingCount = visibleCases.filter(
    (item) => item.status === "INVESTIGATING",
  ).length;

  const overdueCount = visibleCases.filter(
    (item) => getSla(item).type === "OVERDUE",
  ).length;

  // BLOCK 11: Assignee display

  const userNames = new Map(users.map((user) => [String(user.id), user.email]));

  function getOwnerLabel(ownerId) {
    if (ownerId == null) {
      return "Unassigned";
    }

    return userNames.get(String(ownerId)) || `User #${ownerId}`;
  }

  // BLOCK 12: Reset filters

  function resetFilters() {
    setStatus("");
    setSort("priority");
    setClientId("");
    setCause("");
    setSla("");
  }

  // BLOCK 13: Page layout

  return (
    <section className="worklist-page">
      <header>
        <h1>Exception Worklist</h1>

        <p>Prioritize, investigate and resolve reconciliation exceptions.</p>

        <button type="button" onClick={refresh} disabled={loading}>
          Refresh
        </button>
      </header>

      {/* BLOCK 14: Summary cards */}

      {!loading && !error && (
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
            gap: "16px",
            margin: "24px 0",
          }}
        >
          {[
            ["Visible cases", visibleCases.length],
            ["Open", openCount],
            ["Investigating", investigatingCount],
            ["Overdue", overdueCount],
          ].map(([label, count]) => (
            <article
              key={label}
              style={{
                border: "1px solid #64748b",
                borderRadius: "10px",
                padding: "16px",
              }}
            >
              <p>{label}</p>
              <h2>{count}</h2>
            </article>
          ))}
        </div>
      )}

      {/* BLOCK 15: Filter controls */}

      <section aria-label="Worklist filters">
        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            gap: "16px",
            alignItems: "end",
            margin: "24px 0",
          }}
        >
          <label>
            Client
            <br />
            <select
              value={clientId}
              onChange={(e) => setClientId(e.target.value)}
            >
              <option value="">All clients</option>

              {clients.map((client) => (
                <option key={client.id} value={client.id}>
                  {client.name}
                </option>
              ))}
            </select>
          </label>

          <label>
            Status
            <br />
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All statuses</option>

              {STATUSES.map((item) => (
                <option key={item} value={item}>
                  {formatLabel(item)}
                </option>
              ))}
            </select>
          </label>

          <label>
            Cause
            <br />
            <select value={cause} onChange={(e) => setCause(e.target.value)}>
              <option value="">All causes</option>

              {CAUSES.map((item) => (
                <option key={item} value={item}>
                  {formatLabel(item)}
                </option>
              ))}
            </select>
          </label>

          <label>
            SLA
            <br />
            <select value={sla} onChange={(e) => setSla(e.target.value)}>
              <option value="">All deadlines</option>
              <option value="OVERDUE">Overdue</option>
              <option value="DUE_SOON">Due soon</option>
              <option value="ON_TRACK">On track</option>
              <option value="NO_DEADLINE">No deadline</option>
              <option value="RESOLVED">Resolved</option>
            </select>
          </label>

          <label>
            Sort by
            <br />
            <select value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="priority">Priority</option>
              <option value="duedate">Due date</option>
              <option value="age">Age</option>
            </select>
          </label>

          <button type="button" onClick={resetFilters}>
            Reset filters
          </button>
        </div>
      </section>

      {/* BLOCK 16: Loading and error states */}

      {lookupError && <p role="status">{lookupError}</p>}

      {loading && <p role="status">Loading exceptions...</p>}

      {error && (
        <div role="alert">
          <p>{error.message || "Unable to load cases."}</p>

          <button type="button" onClick={refresh}>
            Retry
          </button>
        </div>
      )}

      {!loading && !error && visibleCases.length === 0 && (
        <p>No exceptions match the selected filters.</p>
      )}

      {/* BLOCK 17: Worklist table */}

      {!loading && !error && visibleCases.length > 0 && (
        <div style={{ overflowX: "auto" }}>
          <p>
            Showing {visibleCases.length} of {cases.length} cases
          </p>

          <table
            style={{
              width: "100%",
              borderCollapse: "collapse",
              textAlign: "left",
            }}
          >
            <thead>
              <tr>
                <th>Case</th>
                <th>Vendor / Invoice</th>
                <th>Value</th>
                <th>Cause</th>
                <th>Status</th>
                <th>Age</th>
                <th>Due date</th>
                <th>SLA</th>
                <th>Owner</th>
                <th>Priority</th>
                <th>Next step</th>
                <th>Action</th>
              </tr>
            </thead>

            <tbody>
              {visibleCases.map((caseItem) => {
                const slaInfo = getSla(caseItem);

                return (
                  <tr
                    key={caseItem.caseId}
                    style={{
                      borderBottom: "1px solid #64748b",
                    }}
                  >
                    <td>#{caseItem.caseId}</td>

                    <td>
                      <strong>{caseItem.vendor}</strong>
                      <br />
                      {caseItem.invoice}
                    </td>

                    <td>{formatAmount(caseItem.valueAmount)}</td>

                    <td>{formatLabel(caseItem.cause)}</td>

                    <td>{formatLabel(caseItem.status)}</td>

                    <td>{caseItem.ageDays}d</td>

                    <td>{caseItem.dueDate || "—"}</td>

                    <td>
                      <span
                        style={{
                          color: slaInfo.color,
                          fontWeight: 600,
                        }}
                      >
                        {slaInfo.label}
                      </span>
                    </td>

                    <td>{getOwnerLabel(caseItem.ownerId)}</td>

                    <td>
                      <strong>{formatAmount(caseItem.priorityScore)}</strong>
                    </td>

                    <td>{caseItem.nextStep}</td>

                    <td>
                      <Link to={`/cases/${caseItem.caseId}`}>View case</Link>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
