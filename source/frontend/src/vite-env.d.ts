/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** API base path. Path-only by design: no secret may live in VITE_* variables. */
  readonly VITE_API_BASE_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
