import { useCallback, useEffect, useState } from "react";
import { casesApi } from "../api/cases";

export function useCases({
  status = "",
  sort = "priority",
  clientId = "",
} = {}) {
  // BLOCK 1: Refresh state

  const [refreshVersion, setRefreshVersion] = useState(0);

  // BLOCK 2: Current request identity

  const requestKey = JSON.stringify([status, sort, clientId, refreshVersion]);

  // BLOCK 3: Request result state

  const [result, setResult] = useState({
    requestKey: null,
    cases: [],
    error: null,
  });

  // BLOCK 4: Fetch cases

  useEffect(() => {
    let active = true;

    casesApi
      .listCases({
        status,
        sort,
        clientId,
      })
      .then((data) => {
        if (active) {
          setResult({
            requestKey,
            cases: data,
            error: null,
          });
        }
      })
      .catch((error) => {
        if (active) {
          setResult({
            requestKey,
            cases: [],
            error,
          });
        }
      });

    // BLOCK 5: Ignore outdated responses

    return () => {
      active = false;
    };
  }, [status, sort, clientId, requestKey]);

  // BLOCK 6: Derived loading state

  const loading = result.requestKey !== requestKey;

  const cases = loading ? [] : result.cases;

  const error = loading ? null : result.error;

  // BLOCK 7: Manual refresh

  const refresh = useCallback(() => {
    setRefreshVersion((previous) => previous + 1);
  }, []);

  // BLOCK 8: Public hook interface

  return {
    cases,
    loading,
    error,
    refresh,
  };
}
