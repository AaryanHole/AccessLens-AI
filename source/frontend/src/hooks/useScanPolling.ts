import { useEffect, useRef, useState } from "react";

import { ApiError, toApiError } from "@/api/client";
import { fetchScan, isTerminal } from "@/api/scans";
import type { Scan } from "@/api/types";

const POLL_INTERVAL_MS = 1_200;

export interface ScanPolling {
  scan: Scan | null;
  error: ApiError | null;
  isPolling: boolean;
  refresh: () => void;
}

/** Poll one scan until it reaches a terminal status, aborting on unmount. */
export function useScanPolling(scanId: string | undefined): ScanPolling {
  const [scan, setScan] = useState<Scan | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [isPolling, setIsPolling] = useState(false);
  const [nonce, setNonce] = useState(0);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    if (!scanId) return;

    let active = true;
    let timer: number | undefined;
    const controller = new AbortController();

    const tick = async (): Promise<void> => {
      try {
        const next = await fetchScan(scanId, controller.signal);
        if (!active) return;
        setScan(next);
        setError(null);
        if (isTerminal(next.status)) {
          setIsPolling(false);
          return;
        }
        setIsPolling(true);
        timer = window.setTimeout(() => void tick(), POLL_INTERVAL_MS);
      } catch (cause) {
        if (!active) return;
        if (cause instanceof DOMException && cause.name === "AbortError") return;
        setError(toApiError(cause));
        setIsPolling(false);
      }
    };

    setIsPolling(true);
    void tick();

    return () => {
      active = false;
      controller.abort();
      if (timer !== undefined) window.clearTimeout(timer);
    };
  }, [scanId, nonce]);

  return {
    scan,
    error,
    isPolling,
    refresh: () => setNonce((value) => value + 1),
  };
}
