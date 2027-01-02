import { useEffect, useState } from "react";

import apiClient from "../api/client";
import { clientsApi } from "../api/clients";

// BLOCK 1: Canonical risk tiers

const RISK_TIERS = ["LOW", "MEDIUM", "HIGH", "CRITICAL"];

const RISK_COLORS = {
  LOW: "#16a34a",
  MEDIUM: "#d97706",
  HIGH: "#ea580c",
  CRITICAL: "#dc2626",
};

// BLOCK 2: Display formatting

function formatAmount(value) {
  if (value == null) return "—";

  return Number(value).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function formatScore(value) {
  if (value == null) return "—";

  return Number(value).toFixed(2);
}

// BLOCK 3: Reusable summary card

function SummaryCard({ label, value, color }) {
  return (
    <article
      style={{
        border: "1px solid #64748b",
        borderRadius: "10px",
        padding: "16px",
      }}
    >
      <p>{label}</p>

      <h2 style={{ color: color || "inherit" }}>{value}</h2>
    </article>
  );
}

// BLOCK 4: Vendor risk indicator

function RiskBadge({ riskTier }) {
  return (
    <span
      style={{
        color: RISK_COLORS[riskTier] || "#64748b",
        fontWeight: 600,
        whiteSpace: "nowrap",
      }}
    >
      {riskTier}
    </span>
  );
}

// BLOCK 5: Vendor score indicator

function ScoreBar({ score, riskTier }) {
  const displayWidth = Math.max(0, Math.min(100, Number(score) || 0));

  return (
    <div style={{ minWidth: "110px" }}>
      <strong>{formatScore(score)} / 100</strong>

      <div
        aria-hidden="true"
        style={{
          height: "7px",
          backgroundColor: "#64748b33",
          borderRadius: "5px",
          overflow: "hidden",
          marginTop: "6px",
        }}
      >
        <div
          style={{
            height: "100%",
            width: `${displayWidth}%`,
            backgroundColor: RISK_COLORS[riskTier] || "#64748b",
          }}
        />
      </div>
    </div>
  );
}

// BLOCK 6: Insights for a selected run

function VendorInsights({ runId }) {
  const [result, setResult] = useState({
    data: null,
    error: null,
    requestVersion: -1,
  });

  const [refreshVersion, setRefreshVersion] = useState(0);

  const [risk, setRisk] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState("risk");

  // BLOCK 7: Fetch live insights

  useEffect(() => {
    let active = true;

    apiClient
      .get(`/api/runs/${runId}/insights`)
      .then((response) => {
        if (active) {
          setResult({
            data: response.data,
            error: null,
            requestVersion: refreshVersion,
          });
        }
      })
      .catch((error) => {
        if (active) {
          setResult({
            data: null,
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

  // BLOCK 8: Loading and error handling

  if (loading) {
    return <p role="status">Loading vendor insights...</p>;
  }

  if (result.error || !result.data) {
    return (
      <section role="alert">
        <p>{result.error?.message || "Unable to load vendor insights."}</p>

        <button
          type="button"
          onClick={() => setRefreshVersion((previous) => previous + 1)}
        >
          Retry
        </button>
      </section>
    );
  }

  // BLOCK 9: Canonical insights response

  const { runSummary, anomalies, vendorScorecards } = result.data;

  const vendors = vendorScorecards;

  // BLOCK 10: Vendor filtering

  const searchTerm = search.trim().toLowerCase();

  const visibleVendors = vendors
    .filter((vendor) => {
      if (risk && vendor.riskTier !== risk) {
        return false;
      }

      if (searchTerm && !vendor.vendor.toLowerCase().includes(searchTerm)) {
        return false;
      }

      return true;
    })
    .sort((first, second) => {
      if (sort === "name") {
        return first.vendor.localeCompare(second.vendor);
      }

      if (sort === "records") {
        return second.totalRecords - first.totalRecords;
      }

      if (sort === "score") {
        return Number(second.score) - Number(first.score);
      }

      // Lowest reliability score first.

      return Number(first.score) - Number(second.score);
    });

  // BLOCK 11: Risk summary counts

  const riskCounts = Object.fromEntries(
    RISK_TIERS.map((tier) => [
      tier,
      vendors.filter((vendor) => vendor.riskTier === tier).length,
    ]),
  );

  // BLOCK 12: Insights layout

  return (
    <section style={{ marginTop: "24px" }}>
      <header>
        <h2>Reconciliation #{runSummary.runId}</h2>

        <p>
          Period: {runSummary.period}
          {" | "}
          Mode: {runSummary.mode}
        </p>

        <p>Model: {runSummary.modelVersion || "—"}</p>

        <button
          type="button"
          onClick={() => setRefreshVersion((previous) => previous + 1)}
        >
          Refresh Insights
        </button>
      </header>

      {/* BLOCK 13: Run-level summary */}

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
          gap: "16px",
          margin: "24px 0",
        }}
      >
        <SummaryCard label="Total pairs" value={runSummary.totalPairs} />

        <SummaryCard
          label="Accepted"
          value={runSummary.accepted}
          color="#16a34a"
        />

        <SummaryCard label="Review" value={runSummary.review} color="#d97706" />

        <SummaryCard
          label="Rejected"
          value={runSummary.rejected}
          color="#dc2626"
        />

        <SummaryCard label="Unmatched" value={runSummary.unmatched} />

        <SummaryCard
          label="Average amount"
          value={formatAmount(runSummary.averageAmount)}
        />
      </div>

      {/* BLOCK 14: Vendor risk summary */}

      <h2>Vendor Risk Overview</h2>

      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
          gap: "16px",
          margin: "20px 0",
        }}
      >
        {RISK_TIERS.map((tier) => (
          <SummaryCard
            key={tier}
            label={`${tier} risk`}
            value={riskCounts[tier]}
            color={RISK_COLORS[tier]}
          />
        ))}
      </div>

      {/* BLOCK 15: Run anomaly summary */}

      <section>
        <h2>Reconciliation Anomalies</h2>

        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))",
            gap: "16px",
          }}
        >
          <SummaryCard
            label="Duplicate invoices"
            value={anomalies.duplicateInvoices.length}
          />

          <SummaryCard
            label="High-value outliers"
            value={anomalies.highValueOutliers.length}
          />

          <SummaryCard
            label="Weekend postings"
            value={anomalies.weekendPostings.length}
          />

          <SummaryCard
            label="Off-cycle postings"
            value={anomalies.offCyclePostings.length}
          />

          <SummaryCard
            label="Contradiction overrides"
            value={anomalies.contradictionOverrides.length}
          />
        </div>
      </section>

      {/* BLOCK 16: Vendor filter controls */}

      <section style={{ margin: "24px 0" }}>
        <h2>Vendor Reliability Scorecards</h2>

        <div
          style={{
            display: "flex",
            flexWrap: "wrap",
            alignItems: "end",
            gap: "16px",
          }}
        >
          <label>
            Search vendor
            <br />
            <input
              type="search"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              placeholder="Search by vendor name"
            />
          </label>

          <label>
            Risk tier
            <br />
            <select
              value={risk}
              onChange={(event) => setRisk(event.target.value)}
            >
              <option value="">All risk levels</option>

              {RISK_TIERS.map((tier) => (
                <option key={tier} value={tier}>
                  {tier}
                </option>
              ))}
            </select>
          </label>

          <label>
            Sort by
            <br />
            <select
              value={sort}
              onChange={(event) => setSort(event.target.value)}
            >
              <option value="risk">Highest risk first</option>

              <option value="score">Highest reliability first</option>

              <option value="name">Vendor name</option>

              <option value="records">Most records</option>
            </select>
          </label>

          <button
            type="button"
            onClick={() => {
              setRisk("");
              setSearch("");
              setSort("risk");
            }}
          >
            Reset Filters
          </button>
        </div>
      </section>

      {/* BLOCK 17: Empty state */}

      {visibleVendors.length === 0 ? (
        <p>No vendor scorecards match the selected filters.</p>
      ) : (
        // BLOCK 18: Vendor scorecard table

        <div style={{ overflowX: "auto" }}>
          <p>
            Showing {visibleVendors.length}
            {" of "}
            {vendors.length} vendors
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
                <th>Vendor</th>
                <th>Total records</th>
                <th>Accepted</th>
                <th>Review</th>
                <th>Rejected</th>
                <th>Unmatched</th>
                <th>Duplicates</th>
                <th>Weekend</th>
                <th>Off-cycle</th>
                <th>Contradictions</th>
                <th>Total amount</th>
                <th>Reliability score</th>
                <th>Risk tier</th>
              </tr>
            </thead>

            <tbody>
              {visibleVendors.map((vendor) => (
                <tr
                  key={vendor.vendor}
                  style={{
                    borderBottom: "1px solid #64748b",
                  }}
                >
                  <td>
                    <strong>{vendor.vendor}</strong>
                  </td>

                  <td>{vendor.totalRecords}</td>

                  <td>{vendor.accepted}</td>

                  <td>{vendor.review}</td>

                  <td>{vendor.rejected}</td>

                  <td>{vendor.unmatched}</td>

                  <td>{vendor.duplicateInvoices}</td>

                  <td>{vendor.weekendPostings}</td>

                  <td>{vendor.offCyclePostings}</td>

                  <td>{vendor.contradictionOverrides}</td>

                  <td>{formatAmount(vendor.totalAmount)}</td>

                  <td>
                    <ScoreBar score={vendor.score} riskTier={vendor.riskTier} />
                  </td>

                  <td>
                    <RiskBadge riskTier={vendor.riskTier} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <p style={{ fontSize: "13px" }}>
        Reliability scores and risk classifications are calculated by the
        backend for the selected reconciliation run.
      </p>
    </section>
  );
}

// BLOCK 19: Reconciliation run selector

function VendorRunSelector({ clientId }) {
  const [result, setResult] = useState({
    runs: [],
    loading: true,
    error: null,
  });

  const [runId, setRunId] = useState("");

  const [retryVersion, setRetryVersion] = useState(0);

  // BLOCK 20: Fetch reconciliation runs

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

  // BLOCK 21: Run lookup states

  if (result.loading) {
    return <p role="status">Loading reconciliation runs...</p>;
  }

  if (result.error) {
    return (
      <section role="alert">
        <p>{result.error.message || "Unable to load reconciliation runs."}</p>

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
      </section>
    );
  }

  // BLOCK 22: Run selection controls

  return (
    <section style={{ marginTop: "20px" }}>
      <label>
        Reconciliation run
        <br />
        <select
          value={runId}
          onChange={(event) => setRunId(event.target.value)}
        >
          <option value="">Select reconciliation</option>

          {result.runs.map((run) => (
            <option key={run.reconciliationId} value={run.reconciliationId}>
              #{run.reconciliationId}
              {" — "}
              {run.clientName}
              {" — "}
              {run.period}
              {" — "}
              {run.mode}
            </option>
          ))}
        </select>
      </label>

      {result.runs.length === 0 ? (
        <p>No reconciliation runs available.</p>
      ) : runId ? (
        <VendorInsights key={runId} runId={runId} />
      ) : (
        <p>
          Select a reconciliation run to view vendor reliability scorecards.
        </p>
      )}
    </section>
  );
}

// BLOCK 23: Main vendor page

export default function VendorsPage() {
  const [clients, setClients] = useState([]);
  const [clientId, setClientId] = useState("");
  const [clientError, setClientError] = useState("");

  // BLOCK 24: Load available clients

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

  // BLOCK 25: Page layout

  return (
    <section className="vendors-page">
      <header>
        <h1>Vendor Intelligence</h1>

        <p>
          Monitor vendor reliability, reconciliation anomalies and risk levels.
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

        <VendorRunSelector key={clientId} clientId={clientId} />
      </section>
    </section>
  );
}
