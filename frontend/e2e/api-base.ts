type NodeRuntimeGlobal = typeof globalThis & {
  process: {
    env: Readonly<Record<string, string | undefined>>;
  };
};

const apiBase =
  (globalThis as NodeRuntimeGlobal).process.env.PLAYWRIGHT_API_BASE_URL;

export const API_BASE = apiBase ?? "http://127.0.0.1:8000/api/v1";
