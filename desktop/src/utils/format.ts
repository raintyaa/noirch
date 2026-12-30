export type ModelProvider =
  | "gemini"
  | "claude"
  | "openai"
  | "deepseek"
  | "zai"
  | "custom";

export function cleanDisplayPath(raw: string): string {
  if (raw.startsWith("\\\\?\\UNC\\")) {
    return `\\\\${raw.slice(8)}`;
  }
  if (raw.startsWith("\\\\?\\")) {
    return raw.slice(4);
  }
  return raw;
}

export function formatRelativeTime(iso: string, nowMs: number = Date.now()): string {
  const date = new Date(iso);
  const timeMs = date.getTime();
  if (Number.isNaN(timeMs)) {
    return iso;
  }
  const diffSeconds = Math.max(0, Math.floor((nowMs - timeMs) / 1000));
  if (diffSeconds < 60) {
    return "now";
  }
  const diffMinutes = Math.floor(diffSeconds / 60);
  if (diffMinutes < 60) {
    return `${diffMinutes}m`;
  }
  const diffHours = Math.floor(diffMinutes / 60);
  if (diffHours < 24) {
    return `${diffHours}h`;
  }
  const diffDays = Math.floor(diffHours / 24);
  if (diffDays < 30) {
    return `${diffDays}d`;
  }
  const diffWeeks = Math.floor(diffDays / 7);
  if (diffWeeks < 8) {
    return `${diffWeeks}w`;
  }
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function formatClockTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function detectModelProvider(model: string): ModelProvider {
  const lower = model.trim().toLowerCase();
  if (lower.includes("gemini") || lower.startsWith("ag/gemini")) {
    return "gemini";
  }
  if (lower.includes("claude") || lower.includes("anthropic")) {
    return "claude";
  }
  if (
    lower.includes("gpt") ||
    lower.includes("codex") ||
    lower.includes("openai") ||
    /(^|\/)o[134](-|$)/.test(lower)
  ) {
    return "openai";
  }
  if (lower.includes("deepseek")) {
    return "deepseek";
  }
  if (lower.includes("glm") || lower.includes("zai") || lower.includes("z-ai")) {
    return "zai";
  }
  return "custom";
}

export function providerLabel(provider: ModelProvider): string {
  switch (provider) {
    case "gemini":
      return "Gemini";
    case "claude":
      return "Claude";
    case "openai":
      return "OpenAI";
    case "deepseek":
      return "DeepSeek";
    case "zai":
      return "GLM";
    default:
      return "Model";
  }
}

export function truncateMiddle(text: string, maxLen: number): string {
  if (text.length <= maxLen) {
    return text;
  }
  const keep = Math.max(4, Math.floor((maxLen - 1) / 2));
  return `${text.slice(0, keep)}…${text.slice(text.length - keep)}`;
}
