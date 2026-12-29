/** أنواع الإعدادات التي تُضبط وقت البناء (docs/ARCHITECTURE.md §10). */
/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_URL?: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}
