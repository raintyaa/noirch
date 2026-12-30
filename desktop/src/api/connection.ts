import type { BackendConnection } from "./types";

interface TauriInternals {
  invoke?: <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>;
}

interface TauriWindow {
  __TAURI_INTERNALS__?: TauriInternals;
}

interface TauriConnectionPayload {
  base_url?: string;
  baseUrl?: string;
  token?: string;
}

export interface WindowStatePayload {
  maximized: boolean;
  fullscreen: boolean;
}

const DEFAULT_BASE_URL = "http://127.0.0.1:8765";

export function normalizeBaseUrl(raw: string): string {
  const trimmed = raw.trim();
  if (!trimmed) {
    return DEFAULT_BASE_URL;
  }
  return trimmed.replace(/\/+$/, "");
}

function getTauriInvoke(): TauriInternals["invoke"] | undefined {
  const win = typeof window !== "undefined" ? (window as unknown as TauriWindow) : undefined;
  const invoke = win?.__TAURI_INTERNALS__?.invoke;
  return typeof invoke === "function" ? invoke : undefined;
}

export function isTauriRuntime(): boolean {
  return getTauriInvoke() !== undefined;
}

export async function pickNativeFolder(initialDir?: string): Promise<string | null> {
  const invoke = getTauriInvoke();
  if (!invoke) {
    return null;
  }
  const selected = await invoke<string | null>("pick_folder", {
    initialDir: initialDir?.trim() || null,
  });
  return typeof selected === "string" && selected.trim() ? selected : null;
}

export async function minimizeWindow(): Promise<void> {
  const invoke = getTauriInvoke();
  if (!invoke) {
    return;
  }
  await invoke("window_minimize");
}

export async function toggleMaximizeWindow(): Promise<boolean> {
  const invoke = getTauriInvoke();
  if (!invoke) {
    return false;
  }
  return invoke<boolean>("window_toggle_maximize");
}

export async function toggleFullscreenWindow(): Promise<boolean> {
  const invoke = getTauriInvoke();
  if (!invoke) {
    return false;
  }
  return invoke<boolean>("window_toggle_fullscreen");
}

export async function closeWindow(): Promise<void> {
  const invoke = getTauriInvoke();
  if (!invoke) {
    return;
  }
  await invoke("window_close");
}

export async function startDraggingWindow(): Promise<void> {
  const invoke = getTauriInvoke();
  if (!invoke) {
    return;
  }
  await invoke("window_start_dragging");
}

export async function getWindowState(): Promise<WindowStatePayload> {
  const invoke = getTauriInvoke();
  if (!invoke) {
    return { maximized: false, fullscreen: false };
  }
  return invoke<WindowStatePayload>("window_get_state");
}

export async function resolveInitialConnection(): Promise<BackendConnection> {
  const invoke = getTauriInvoke();

  if (invoke) {
    try {
      const payload = await invoke<TauriConnectionPayload>("get_backend_connection");
      const rawUrl = payload.baseUrl ?? payload.base_url;
      const token = payload.token?.trim() ?? "";
      if (rawUrl && token) {
        return {
          baseUrl: normalizeBaseUrl(rawUrl),
          token,
          source: "tauri",
        };
      }
    } catch {
      // Fall through to Vite env vars or manual connection form.
    }
  }

  const envUrl = import.meta.env.VITE_NOIRCH_URL as string | undefined;
  const envToken = import.meta.env.VITE_NOIRCH_TOKEN as string | undefined;
  if (envUrl?.trim() && envToken?.trim()) {
    return {
      baseUrl: normalizeBaseUrl(envUrl),
      token: envToken.trim(),
      source: "env",
    };
  }

  return {
    baseUrl: envUrl?.trim() ? normalizeBaseUrl(envUrl) : DEFAULT_BASE_URL,
    token: "",
    source: "manual",
  };
}
