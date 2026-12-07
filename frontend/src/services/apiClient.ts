import type { ApiErrorEnvelope } from "@/types/api";

const DEFAULT_API_BASE_URL = "http://localhost:8000/api/v1";

type TokenProvider = () => Promise<string | null> | string | null;
type UnauthorizedHandler = () => void;

let tokenProvider: TokenProvider | null = null;
let unauthorizedHandler: UnauthorizedHandler | null = null;

export function registerAuthClientHooks(
  getToken: TokenProvider | null,
  onUnauthorized?: UnauthorizedHandler | null
): void {
  tokenProvider = getToken;
  unauthorizedHandler = onUnauthorized ?? null;
}

export function getApiBaseUrl(): string {
  const configured = import.meta.env.VITE_API_BASE_URL as string | undefined;
  return (configured && configured.trim()) || DEFAULT_API_BASE_URL;
}

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId?: string;

  constructor(message: string, status: number, code = "API_ERROR", requestId?: string) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

export async function apiRequest<T>(
  path: string,
  init?: RequestInit & { skipAuth?: boolean; accessTokenOverride?: string }
): Promise<T> {
  const baseUrl = getApiBaseUrl().replace(/\/$/, "");
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${baseUrl}${normalizedPath}`;

  let authHeader: Record<string, string> = {};
  if (!init?.skipAuth) {
    const token = init?.accessTokenOverride ?? (tokenProvider ? await tokenProvider() : null);
    if (token) {
      authHeader = { Authorization: `Bearer ${token}` };
    }
  }

  const isFormData = typeof FormData !== "undefined" && init?.body instanceof FormData;

  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(!isFormData && init?.body ? { "Content-Type": "application/json" } : {}),
        ...authHeader,
        ...init?.headers,
      },
    });
  } catch {
    throw new ApiClientError(
      "Unable to reach the GramLens backend API. Verify FastAPI is running and CORS is configured.",
      0,
      "NETWORK_UNREACHABLE"
    );
  }

  const contentType = response.headers.get("content-type") ?? "";
  const isJson = contentType.includes("application/json");
  const payload = isJson ? await response.json() : null;

  if (!response.ok) {
    if (response.status === 401 && unauthorizedHandler && !init?.skipAuth) {
      unauthorizedHandler();
    }
    const envelope = payload as ApiErrorEnvelope | null;
    if (envelope?.error) {
      throw new ApiClientError(
        envelope.error.message,
        response.status,
        envelope.error.code,
        envelope.error.request_id
      );
    }
    throw new ApiClientError(
      `Request failed with status ${response.status}`,
      response.status,
      `HTTP_${response.status}`
    );
  }

  return payload as T;
}

export async function apiDownload(
  path: string,
  filename: string,
  init?: RequestInit
): Promise<void> {
  const baseUrl = getApiBaseUrl().replace(/\/$/, "");
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const token = tokenProvider ? await tokenProvider() : null;
  const response = await fetch(`${baseUrl}${normalizedPath}`, {
    ...init,
    headers: {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) {
    throw new ApiClientError(
      `Export failed with status ${response.status}`,
      response.status,
      `HTTP_${response.status}`
    );
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
