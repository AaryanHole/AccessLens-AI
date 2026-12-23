import { api } from "./client";
import type { Health, Meta } from "./types";

/** Liveness and component status. Cheap enough to poll. */
export function fetchHealth(signal?: AbortSignal): Promise<Health> {
  return api.get<Health>("/health", signal);
}

/** Capabilities, limits and the honesty disclaimer. */
export function fetchMeta(signal?: AbortSignal): Promise<Meta> {
  return api.get<Meta>("/meta", signal);
}
