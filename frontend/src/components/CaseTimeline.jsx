// BLOCK 1: Canonical event presentation

const EVENT_CONFIG = {
  CREATED: {
    label: "Case created",
    color: "#2563eb",
  },

  STATUS_CHANGED: {
    label: "Status changed",
    color: "#d97706",
  },

  OWNER_CHANGED: {
    label: "Owner changed",
    color: "#7c3aed",
  },

  NOTE: {
    label: "Investigation note",
    color: "#64748b",
  },

  CLOSURE_PROPOSED: {
    label: "Closure proposed",
    color: "#16a34a",
  },
};

// BLOCK 2: Timestamp formatting

function formatTimestamp(value) {
  if (!value) return "Timestamp unavailable";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return date.toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

// BLOCK 3: Timeline component

export default function CaseTimeline({ events = [], users = [] }) {
  // BLOCK 4: Actor lookup

  const userNames = new Map(users.map((user) => [String(user.id), user.email]));

  function getActorLabel(actorId) {
    if (actorId == null) {
      return "System";
    }

    return userNames.get(String(actorId)) || `User #${actorId}`;
  }

  // BLOCK 5: Empty state

  if (events.length === 0) {
    return (
      <section className="case-timeline">
        <h2>Case Timeline</h2>
        <p>No audit events available.</p>
      </section>
    );
  }

  // BLOCK 6: Render append-only audit history

  return (
    <section className="case-timeline">
      <h2>Case Timeline</h2>

      <p>Complete audit history of this exception.</p>

      <ol
        style={{
          listStyle: "none",
          padding: 0,
          margin: "24px 0",
        }}
      >
        {events.map((event) => {
          const config = EVENT_CONFIG[event.eventType] || {
            label: event.eventType,
            color: "#64748b",
          };

          return (
            <li
              key={event.id}
              style={{
                position: "relative",
                borderLeft: `3px solid ${config.color}`,
                padding: "0 0 24px 20px",
                marginLeft: "8px",
              }}
            >
              {/* BLOCK 7: Timeline marker */}

              <span
                aria-hidden="true"
                style={{
                  position: "absolute",
                  left: "-7px",
                  top: "5px",
                  width: "11px",
                  height: "11px",
                  borderRadius: "50%",
                  backgroundColor: config.color,
                }}
              />

              {/* BLOCK 8: Event information */}

              <article
                style={{
                  border: "1px solid #64748b",
                  borderRadius: "8px",
                  padding: "16px",
                }}
              >
                <div
                  style={{
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    flexWrap: "wrap",
                    gap: "8px",
                  }}
                >
                  <strong
                    style={{
                      color: config.color,
                    }}
                  >
                    {config.label}
                  </strong>

                  <time dateTime={event.createdAt}>
                    {formatTimestamp(event.createdAt)}
                  </time>
                </div>

                <p>By: {getActorLabel(event.actorId)}</p>

                <span
                  style={{
                    fontSize: "12px",
                    fontWeight: 600,
                  }}
                >
                  {event.eventType}
                </span>

                {/* BLOCK 9: Original audit note */}

                {event.note && (
                  <p
                    style={{
                      whiteSpace: "pre-wrap",
                      overflowWrap: "anywhere",
                    }}
                  >
                    {event.note}
                  </p>
                )}

                {/* BLOCK 10: Carry-over warning */}

                {event.eventType === "CLOSURE_PROPOSED" && (
                  <div
                    role="note"
                    style={{
                      borderLeft: "3px solid #d97706",
                      padding: "10px 12px",
                      marginTop: "12px",
                    }}
                  >
                    <strong>Human review required</strong>

                    <p>
                      A potential match has been identified in a later
                      reconciliation period. This proposal does not
                      automatically resolve the exception.
                    </p>
                  </div>
                )}
              </article>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
