import { useEffect, useState } from "react";

import apiClient from "../api/client";
import { clientsApi } from "../api/clients";

// BLOCK 1: Timestamp formatting

function formatTimestamp(value) {
  if (!value) return "—";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return date.toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

// BLOCK 2: Safe CSV cell formatting

function escapeCsv(value) {
  let text = String(value ?? "");

  // Prevent spreadsheet formula execution.

  if (/^[\s]*[=+\-@]|^[\t\r\n]/.test(text)) {
    text = `'${text}`;
  }

  return `"${text.replaceAll('"', '""')}"`;
}

// BLOCK 3: Export selected errors as CSV

function exportErrors(importId, errors) {
  const headers = ["rowNumber", "field", "message"];

  const rows = errors.map((error) => [
    error.rowNumber,
    error.field,
    error.message,
  ]);

  const csv = [headers, ...rows]
    .map((row) => row.map(escapeCsv).join(","))
    .join("\r\n");

  const blob = new Blob(["\uFEFF", csv], {
    type: "text/csv;charset=utf-8;",
  });

  const url = URL.createObjectURL(blob);

  const link = document.createElement("a");

  link.href = url;
  link.download = `import-${importId}-errors.csv`;

  document.body.appendChild(link);

  link.click();
  link.remove();

  setTimeout(() => {
    URL.revokeObjectURL(url);
  }, 1000);
}

// BLOCK 4: Import batch summary

function ImportSummary({ batch }) {
  const fields = [
    ["Import ID", `#${batch.importId}`],
    ["Client ID", batch.clientId],
    ["Source", batch.source],
    ["Period", batch.period],
    ["Total rows", batch.rowCount],
    ["Valid rows", batch.validRows],
    ["Error count", batch.errorCount],
    ["Imported at", formatTimestamp(batch.createdAt)],
  ];

  return (
    <section
      style={{
        border: "1px solid #64748b",
        borderRadius: "10px",
        padding: "20px",
        margin: "24px 0",
      }}
    >
      <h2>Import Batch Summary</h2>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))",
          gap: "16px",
        }}
      >
        {fields.map(([label, value]) => (
          <div key={label}>
            <p
              style={{
                fontSize: "13px",
                opacity: 0.75,
              }}
            >
              {label}
            </p>

            <strong
              style={{
                color:
                  label === "Error count" && batch.errorCount > 0
                    ? "#dc2626"
                    : "inherit",
              }}
            >
              {value ?? "—"}
            </strong>
          </div>
        ))}
      </div>

      {batch.fileSha256 && (
        <details style={{ marginTop: "20px" }}>
          <summary>File SHA-256</summary>

          <code
            style={{
              overflowWrap: "anywhere",
            }}
          >
            {batch.fileSha256}
          </code>
        </details>
      )}
    </section>
  );
}

// BLOCK 5: Selected import error viewer

function ImportErrorViewer({ batch }) {
  const importId = batch.importId;

  const [result, setResult] = useState({
    errors: [],
    error: null,
    requestVersion: -1,
  });

  const [refreshVersion, setRefreshVersion] = useState(0);

  const [field, setField] = useState("");
  const [search, setSearch] = useState("");

  // BLOCK 6: Fetch row-level errors

  useEffect(() => {
    let active = true;

    apiClient
      .get(`/api/imports/${importId}/errors`)
      .then((response) => {
        if (active) {
          setResult({
            errors: response.data,
            error: null,
            requestVersion: refreshVersion,
          });
        }
      })
      .catch((error) => {
        if (active) {
          setResult({
            errors: [],
            error,
            requestVersion: refreshVersion,
          });
        }
      });

    return () => {
      active = false;
    };
  }, [importId, refreshVersion]);

  const loading = result.requestVersion !== refreshVersion;

  // BLOCK 7: Derive available field options

  const availableFields = [
    ...new Set(result.errors.map((error) => error.field).filter(Boolean)),
  ].sort();

  // BLOCK 8: Search and field filtering

  const searchTerm = search.trim().toLowerCase();

  const visibleErrors = result.errors
    .filter((error) => {
      if (field && error.field !== field) {
        return false;
      }

      if (!searchTerm) {
        return true;
      }

      const rowNumber = String(error.rowNumber);

      const fieldName = String(error.field ?? "").toLowerCase();

      const message = String(error.message ?? "").toLowerCase();

      return (
        rowNumber.includes(searchTerm) ||
        fieldName.includes(searchTerm) ||
        message.includes(searchTerm)
      );
    })
    .sort((first, second) => first.rowNumber - second.rowNumber);

  // BLOCK 9: Refresh errors

  function refreshErrors() {
    setRefreshVersion((previous) => previous + 1);
  }

  // BLOCK 10: Error viewer layout

  return (
    <section className="import-error-viewer">
      <ImportSummary batch={batch} />

      <h2>Row-Level Validation Errors</h2>

      <p>Review rejected CSV rows and their validation messages.</p>

      <button type="button" onClick={refreshErrors} disabled={loading}>
        Refresh Errors
      </button>

      {/* BLOCK 11: Loading state */}

      {loading && <p role="status">Loading import errors...</p>}

      {/* BLOCK 12: API failure state */}

      {!loading && result.error && (
        <div role="alert">
          <p>{result.error.message || "Unable to load import errors."}</p>

          <button type="button" onClick={refreshErrors}>
            Retry
          </button>
        </div>
      )}

      {/* BLOCK 13: Successful error retrieval */}

      {!loading && !result.error && (
        <>
          {/* BLOCK 14: Filter controls */}

          <div
            style={{
              display: "flex",
              flexWrap: "wrap",
              alignItems: "end",
              gap: "16px",
              margin: "24px 0",
            }}
          >
            <label>
              Field
              <br />
              <select
                value={field}
                onChange={(event) => setField(event.target.value)}
              >
                <option value="">All fields</option>

                {availableFields.map((item) => (
                  <option key={item} value={item}>
                    {item}
                  </option>
                ))}
              </select>
            </label>

            <label>
              Search errors
              <br />
              <input
                type="search"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
                placeholder="Row, field or message"
              />
            </label>

            <button
              type="button"
              onClick={() => {
                setField("");
                setSearch("");
              }}
            >
              Reset Filters
            </button>

            {/* BLOCK 15: CSV export */}

            <button
              type="button"
              disabled={visibleErrors.length === 0}
              onClick={() => exportErrors(importId, visibleErrors)}
            >
              Export Errors CSV
            </button>
          </div>

          {/* BLOCK 16: Empty states */}

          {result.errors.length === 0 ? (
            <p role="status">
              No validation errors were recorded for this import batch.
            </p>
          ) : visibleErrors.length === 0 ? (
            <p>No errors match the selected filters.</p>
          ) : (
            // BLOCK 17: Validation error table

            <div style={{ overflowX: "auto" }}>
              <p>
                Showing {visibleErrors.length}
                {" of "}
                {result.errors.length} errors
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
                    <th>CSV Row Number</th>
                    <th>Field</th>
                    <th>Validation Message</th>
                  </tr>
                </thead>

                <tbody>
                  {visibleErrors.map((error, index) => (
                    <tr
                      key={`${error.rowNumber}-${error.field}-${index}`}
                      style={{
                        borderBottom: "1px solid #64748b",
                      }}
                    >
                      <td>{error.rowNumber}</td>

                      <td>
                        <strong
                          style={{
                            color: "#d97706",
                          }}
                        >
                          {error.field}
                        </strong>
                      </td>

                      <td
                        style={{
                          whiteSpace: "pre-wrap",
                          overflowWrap: "anywhere",
                        }}
                      >
                        {error.message}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </section>
  );
}

// BLOCK 18: Import batch selector

function ImportBatchSelector({ clientId }) {
  const [result, setResult] = useState({
    batches: [],
    loading: true,
    error: null,
  });

  const [importId, setImportId] = useState("");

  const [retryVersion, setRetryVersion] = useState(0);

  // BLOCK 19: Retrieve import batches

  useEffect(() => {
    let active = true;

    apiClient
      .get("/api/imports", {
        params: clientId ? { clientId } : {},
      })
      .then((response) => {
        if (active) {
          setResult({
            batches: response.data,
            loading: false,
            error: null,
          });
        }
      })
      .catch((error) => {
        if (active) {
          setResult({
            batches: [],
            loading: false,
            error,
          });
        }
      });

    return () => {
      active = false;
    };
  }, [clientId, retryVersion]);

  // BLOCK 20: Batch loading and failure states

  if (result.loading) {
    return <p role="status">Loading import batches...</p>;
  }

  if (result.error) {
    return (
      <section role="alert">
        <p>{result.error.message || "Unable to load import batches."}</p>

        <button
          type="button"
          onClick={() => {
            setResult({
              batches: [],
              loading: true,
              error: null,
            });

            setRetryVersion((previous) => previous + 1);
          }}
        >
          Retry
        </button>
      </section>
    );
  }

  // BLOCK 21: Selected import batch

  const selectedBatch = result.batches.find(
    (batch) => String(batch.importId) === importId,
  );

  // BLOCK 22: Batch selection controls

  return (
    <section style={{ marginTop: "20px" }}>
      <label>
        Import batch
        <br />
        <select
          value={importId}
          onChange={(event) => setImportId(event.target.value)}
        >
          <option value="">Select import batch</option>

          {result.batches.map((batch) => (
            <option key={batch.importId} value={batch.importId}>
              #{batch.importId}
              {" — "}
              {batch.source}
              {" — "}
              {batch.period}
              {" — "}
              {batch.errorCount} errors
            </option>
          ))}
        </select>
      </label>

      {result.batches.length === 0 ? (
        <p>No import batches available.</p>
      ) : selectedBatch ? (
        <ImportErrorViewer key={selectedBatch.importId} batch={selectedBatch} />
      ) : (
        <p>Select an import batch to inspect its validation errors.</p>
      )}
    </section>
  );
}

// BLOCK 23: Main Import Errors page

export default function ImportErrorsPage() {
  const [clients, setClients] = useState([]);

  const [clientId, setClientId] = useState("");

  const [clientError, setClientError] = useState("");

  // BLOCK 24: Fetch clients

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

  // BLOCK 25: Main page layout

  return (
    <section className="import-errors-page">
      <header>
        <h1>Import Errors</h1>

        <p>
          Inspect CSV validation failures, identify affected rows and export
          error reports for correction.
        </p>
      </header>

      {clientError && <p role="alert">{clientError}</p>}

      <section style={{ marginTop: "24px" }}>
        <label>
          Client
          <br />
          <select
            value={clientId}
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

        <ImportBatchSelector key={clientId} clientId={clientId} />
      </section>
    </section>
  );
}
