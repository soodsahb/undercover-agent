// A React "hook" that loads data from the backend and keeps it fresh.
//
// Every page uses it. You give it a function that fetches something. It gives
// back { data, error, reload }, and the page redraws whenever those change.
// With REFRESH_MS the data is fetched again every 2 seconds, which is how the
// queue, the to-do list and the agent's steps update while the agent works.

import { useCallback, useEffect, useState } from "react";
import { ApiError } from "./api";

// How often live pages ask the backend for fresh data, in milliseconds.
export const REFRESH_MS = 2000;

export interface Loaded<T> {
  data?: T;
  error?: Error;
  reload: () => void;
}

// Loads data once, or again every refreshMs milliseconds when that's given,
// stopping if the data isn't found, and again whenever reload is called.
// `load` must keep the same identity between renders, as with useCallback.
export function useLoad<T>(
  load: () => Promise<T>,
  refreshMs?: number,
): Loaded<T> {
  const [loaded, setLoaded] = useState<Omit<Loaded<T>, "reload">>({});
  const [version, setVersion] = useState(0);

  useEffect(() => {
    let active = true;
    const fetchNow = () => {
      load().then(
        (data) => {
          if (active) setLoaded({ data });
        },
        (error: unknown) => {
          if (error instanceof ApiError && error.status === 404)
            clearInterval(timer);
          if (active)
            setLoaded((previous) => ({
              data: previous.data,
              error:
                error instanceof Error
                  ? error
                  : new Error("The request failed"),
            }));
        },
      );
    };
    fetchNow();
    const timer =
      refreshMs === undefined ? undefined : setInterval(fetchNow, refreshMs);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [load, refreshMs, version]);

  const reload = useCallback(() => {
    setVersion((current) => current + 1);
  }, []);
  return { ...loaded, reload };
}
