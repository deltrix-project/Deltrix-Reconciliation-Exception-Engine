import { useCallback, useEffect, useRef, useState } from "react";
import { casesApi } from "../api/cases";

// BLOCK 1: Case detail hook

export function useCaseDetail(caseId) {
  // BLOCK 2: Request and refresh state

  const [refreshVersion, setRefreshVersion] = useState(0);

  const requestKey = JSON.stringify([caseId, refreshVersion]);

  const [result, setResult] = useState({
    requestKey: null,
    data: null,
    error: null,
  });

  // BLOCK 3: Mutation state

  const [saving, setSaving] = useState(false);
  const [actionError, setActionError] = useState(null);
  const [conflict, setConflict] = useState(false);

  const mutationLock = useRef(false);
  const requestGeneration = useRef(0);

  // BLOCK 4: Fetch latest case details

  useEffect(() => {
    let active = true;

    requestGeneration.current += 1;

    casesApi
      .getCase(caseId)
      .then((data) => {
        if (active) {
          setResult({
            requestKey,
            data,
            error: null,
          });

          setConflict(false);
        }
      })
      .catch((error) => {
        if (active) {
          setResult({
            requestKey,
            data: null,
            error,
          });
        }
      });

    return () => {
      active = false;
      requestGeneration.current += 1;
    };
  }, [caseId, requestKey]);

  // BLOCK 5: Derived request state

  const loading = result.requestKey !== requestKey;

  const caseDetail = loading ? null : result.data;

  const error = loading ? null : result.error;

  // BLOCK 6: Reload latest version

  const reloadLatest = useCallback(() => {
    if (mutationLock.current) return;

    setActionError(null);

    setRefreshVersion((previous) => previous + 1);
  }, []);

  // BLOCK 7: Update case with optimistic locking

  async function updateCase(changes) {
    if (!caseDetail || loading || conflict || mutationLock.current) {
      return false;
    }

    mutationLock.current = true;

    const generation = requestGeneration.current;

    setSaving(true);
    setActionError(null);

    try {
      const updated = await casesApi.patchCase(caseId, {
        ...changes,
        version: caseDetail.version,
      });

      if (generation !== requestGeneration.current) {
        return false;
      }

      setResult({
        requestKey,
        data: updated,
        error: null,
      });

      setConflict(false);

      return true;
    } catch (err) {
      if (generation === requestGeneration.current) {
        if (err.status === 409) {
          setConflict(true);
        }

        setActionError(err);
      }

      return false;
    } finally {
      mutationLock.current = false;
      setSaving(false);
    }
  }

  // BLOCK 8: Append a manual note

  async function addNote(note) {
    if (!caseDetail || loading || conflict || mutationLock.current) {
      return false;
    }

    const cleanNote = note.trim();

    if (!cleanNote || cleanNote.length > 500) {
      setActionError({
        status: 400,
        message: "Note must contain 1 to 500 characters.",
      });

      return false;
    }

    mutationLock.current = true;

    const generation = requestGeneration.current;

    setSaving(true);
    setActionError(null);

    try {
      const event = await casesApi.addEvent(caseId, cleanNote);

      if (generation !== requestGeneration.current) {
        return false;
      }

      setResult((previous) => ({
        ...previous,
        data: {
          ...previous.data,
          events: [...previous.data.events, event],
        },
      }));

      return true;
    } catch (err) {
      if (generation === requestGeneration.current) {
        if (err.status === 409) {
          setConflict(true);
        }

        setActionError(err);
      }

      return false;
    } finally {
      mutationLock.current = false;
      setSaving(false);
    }
  }

  // BLOCK 9: Clear action errors

  function clearActionError() {
    setActionError(null);
  }

  // BLOCK 10: Public hook interface

  return {
    caseDetail,
    loading,
    error,
    saving,
    actionError,
    conflict,
    updateCase,
    addNote,
    reloadLatest,
    clearActionError,
  };
}
