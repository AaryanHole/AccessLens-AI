import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, toApiError } from "@/api/client";

export interface ApiResource<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
}

export type Loader<T> = (signal: AbortSignal) => Promise<T>;

/**
 * Run one API read, abort it on unmount, and expose an explicit reload.
 *
 * `loader` is read through a ref so an inline arrow function does not re-run the
 * request on every render; `deps` decides when a new request is needed.
 */
export function useApiResource<T>(loader: Loader<T>, deps: readonly unknown[] = []): ApiResource<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(true);
  const [nonce, setNonce] = useState(0);

  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  useEffect(() => {
    const controller = new AbortController();
    let active = true;

    setLoading(true);
    setError(null);

    loaderRef
      .current(controller.signal)
      .then((value) => {
        if (!active) return;
        setData(value);
      })
      .catch((cause: unknown) => {
        if (!active) return;
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setError(toApiError(cause));
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      controller.abort();
    };
    // The spread is intentional: callers own the dependency list.
  }, [nonce, ...deps]);

  const reload = useCallback(() => setNonce((value) => value + 1), []);

  return { data, error, loading, reload };
}
