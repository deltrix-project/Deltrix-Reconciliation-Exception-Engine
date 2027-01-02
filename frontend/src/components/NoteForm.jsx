import { useState } from "react";

// BLOCK 1: Maximum note length

const MAX_NOTE_LENGTH = 500;

// BLOCK 2: Note form component

export default function NoteForm({
  onSubmit,
  saving = false,
  disabled = false,
}) {
  // BLOCK 3: Local form state

  const [note, setNote] = useState("");
  const [validationError, setValidationError] = useState("");

  const cleanNote = note.trim();

  const isDisabled = saving || disabled;

  // BLOCK 4: Handle note changes

  function handleChange(event) {
    setNote(event.target.value);
    setValidationError("");
  }

  // BLOCK 5: Validate and submit

  async function handleSubmit(event) {
    event.preventDefault();

    if (isDisabled) {
      return;
    }

    if (!cleanNote) {
      setValidationError("Please enter an investigation note.");
      return;
    }

    if (cleanNote.length > MAX_NOTE_LENGTH) {
      setValidationError("Note cannot exceed 500 characters.");
      return;
    }

    setValidationError("");

    // BLOCK 6: Submit through parent component

    const success = await onSubmit(cleanNote);

    // BLOCK 7: Clear only after successful submission

    if (success) {
      setNote("");
    }
  }

  // BLOCK 8: Form layout

  return (
    <section
      className="note-form"
      style={{
        border: "1px solid #64748b",
        borderRadius: "10px",
        padding: "20px",
        margin: "24px 0",
      }}
    >
      <h2>Add Investigation Note</h2>

      <p>
        Record findings, observations or follow-up actions. Notes become part of
        the permanent case audit history.
      </p>

      <form onSubmit={handleSubmit}>
        {/* BLOCK 9: Note input */}

        <label htmlFor="case-note">Investigation note</label>

        <textarea
          id="case-note"
          name="note"
          value={note}
          onChange={handleChange}
          placeholder="Enter your investigation findings..."
          maxLength={MAX_NOTE_LENGTH}
          rows={5}
          disabled={isDisabled}
          aria-invalid={Boolean(validationError)}
          aria-describedby={
            validationError
              ? "note-counter note-validation-error"
              : "note-counter"
          }
          style={{
            display: "block",
            width: "100%",
            boxSizing: "border-box",
            resize: "vertical",
            padding: "12px",
            marginTop: "8px",
          }}
        />

        {/* BLOCK 10: Character counter */}

        <div
          id="note-counter"
          style={{
            textAlign: "right",
            fontSize: "12px",
            marginTop: "6px",
            color: note.length >= MAX_NOTE_LENGTH ? "#d97706" : "inherit",
          }}
        >
          {note.length} / {MAX_NOTE_LENGTH} characters
        </div>

        {/* BLOCK 11: Validation and disabled state */}

        {validationError && (
          <p
            id="note-validation-error"
            role="alert"
            style={{ color: "#dc2626" }}
          >
            {validationError}
          </p>
        )}

        {disabled && (
          <p role="status">
            Note submission is currently unavailable. Reload the latest case if
            a conflict has occurred.
          </p>
        )}

        {/* BLOCK 12: Submission controls */}

        <div
          style={{
            display: "flex",
            gap: "12px",
            marginTop: "16px",
          }}
        >
          <button
            type="submit"
            disabled={isDisabled || !cleanNote || note.length > MAX_NOTE_LENGTH}
          >
            {saving ? "Saving note..." : "Add Note"}
          </button>

          <button
            type="button"
            disabled={isDisabled || !note}
            onClick={() => {
              setNote("");
              setValidationError("");
            }}
          >
            Clear
          </button>
        </div>
      </form>
    </section>
  );
}
