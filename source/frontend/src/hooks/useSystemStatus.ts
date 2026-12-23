import { createContext, createElement, useContext, type ReactNode } from "react";

import { fetchHealth, fetchMeta } from "@/api/system";
import type { Health, Meta } from "@/api/types";

import { useApiResource, type ApiResource } from "./useApiResource";

interface SystemStatusContextValue {
  health: ApiResource<Health>;
  meta: ApiResource<Meta>;
}

const SystemStatusContext = createContext<SystemStatusContextValue | null>(null);

export function SystemStatusProvider({ children }: { children: ReactNode }) {
  const health = useApiResource(fetchHealth);
  const meta = useApiResource(fetchMeta);

  return createElement(
    SystemStatusContext.Provider,
    { value: { health, meta } },
    children,
  );
}

export function useHealth(): ApiResource<Health> {
  const ctx = useContext(SystemStatusContext);
  if (!ctx) {
    throw new Error("useHealth must be used inside SystemStatusProvider");
  }
  return ctx.health;
}

export function useMeta(): ApiResource<Meta> {
  const ctx = useContext(SystemStatusContext);
  if (!ctx) {
    throw new Error("useMeta must be used inside SystemStatusProvider");
  }
  return ctx.meta;
}
