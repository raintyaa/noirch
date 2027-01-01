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

const TOKEN_DISPLAY_MAP: Record<string, string> = {
  gpt: "GPT",
  oss: "OSS",
  glm: "GLM",
  deepseek: "DeepSeek",
  xhigh: "XHigh",
  mimo: "MiMo",
  o1: "o1",
  o3: "o3",
  o4: "o4",
  r1: "R1",
  exp: "Exp",
  pro: "Pro",
  max: "Max",
  mini: "Mini",
  nano: "Nano",
  flash: "Flash",
  turbo: "Turbo",
  ultra: "Ultra",
  high: "High",
  low: "Low",
  medium: "Medium",
  latest: "Latest",
};

function formatModelToken(token: string): string {
  const lower = token.toLowerCase();
  const mapped = TOKEN_DISPLAY_MAP[lower];
  if (mapped) {
    return mapped;
  }
  if (/^v\d+(?:\.\d+)*$/i.test(token)) {
    return token.toUpperCase();
  }
  if (/^\d+[bm]$/i.test(token)) {
    return token.toUpperCase();
  }
  if (/^\d+(?:\.\d+)?$/.test(token)) {
    return token;
  }
  return token.charAt(0).toUpperCase() + token.slice(1);
}

/**
 * Format a 9Router model route ID into a readable display name.
 * Examples:
 * - "ag/gemini-4-neon-high" -> "Gemini 4 Neon High"
 * - "ag/claude-sonnet-5-5" -> "Claude Sonnet 5.5"
 * - "cx/gpt-6-luna" -> "GPT-6 Luna"
 * - "ds/deepseek-v4.1-flash" -> "DeepSeek V4.1 Flash"
 */
export function formatModelDisplayName(model: string): string {
  const trimmed = model.trim();
  if (!trimmed) {
    return "";
  }
  const slashIdx = trimmed.indexOf("/");
  let body = slashIdx >= 0 ? trimmed.slice(slashIdx + 1) : trimmed;
  // Normalize bracket tags such as "[1m]" into readable suffix tokens.
  const bracketMatches = body.match(/\[([^\]]+)\]/g) ?? [];
  body = body.replace(/\[[^\]]+\]/g, "").trim();

  const rawParts = body.split(/[-_\s]+/).filter(Boolean);
  const formattedParts: string[] = [];

  for (let i = 0; i < rawParts.length; i += 1) {
    const cur = rawParts[i] ?? "";
    const next = rawParts[i + 1] ?? "";
    const curLower = cur.toLowerCase();

    // Join "gpt" + "6" -> "GPT-6", "gpt" + "5.6" -> "GPT-5.6"
    if (curLower === "gpt" && /^\d+(?:\.\d+)?$/.test(next)) {
      formattedParts.push(`GPT-${next}`);
      i += 1;
      continue;
    }

    // Join adjacent single-digit version pairs like "5" + "5" -> "5.5", "4" + "6" -> "4.6"
    if (
      /^\d$/.test(cur) &&
      /^\d$/.test(next) &&
      i > 0 &&
      !/^(gpt|o\d|gemini)$/i.test(rawParts[i - 1] ?? "")
    ) {
      formattedParts.push(`${cur}.${next}`);
      i += 1;
      continue;
    }

    formattedParts.push(formatModelToken(cur));
  }

  for (const tag of bracketMatches) {
    const inner = tag.slice(1, -1).trim();
    if (inner) {
      formattedParts.push(`(${formatModelToken(inner)})`);
    }
  }

  return formattedParts.join(" ");
}

export function formatAgentNickname(
  model: string,
  roleName: string,
): { modelLabel: string; roleTag: string; full: string } {
  const cleanedRole = roleName.trim() || "Agent";
  const modelLabel = formatModelDisplayName(model);
  if (!modelLabel) {
    return { modelLabel: "", roleTag: cleanedRole, full: cleanedRole };
  }
  return {
    modelLabel,
    roleTag: cleanedRole,
    full: `${modelLabel} [${cleanedRole}]`,
  };
}

export function stripMarkdownPreview(text: string, maxLen = 84): string {
  const compact = text
    .replace(/```[\s\S]*?```/g, " [code] ")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/^#{1,6}\s+/gm, "")
    .replace(/[*_~>-]{1,3}/g, " ")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
  if (compact.length <= maxLen) {
    return compact;
  }
  return `${compact.slice(0, maxLen - 1).trimEnd()}…`;
}

const CONTROL_FENCE_MARKER = "```noirch-control";
const PARTIAL_CONTROL_FENCE_RE = /\r?\n?`{1,3}(?:n(?:o(?:i(?:r(?:c(?:h(?:-(?:c(?:o(?:n(?:t(?:r(?:o(?:l)?)?)?)?)?)?)?)?)?)?)?)?)?)?$/i;

/**
 * Clean raw streaming output for live display in chat transcript.
 * - Legacy pure-JSON outputs (`{...}` or ```` ```json ````) return `""` so raw
 *   JSON braces never flash while streaming.
 * - Trailing ```` ```noirch-control ```` blocks and partial fence prefixes at
 *   the tail are stripped so only clean Markdown streams live.
 */
export function sanitizeStreamingPreview(raw: string): string {
  const lead = raw.trimStart();
  if (!lead) {
    return "";
  }
  if (lead.startsWith("{") || /^```json\b/i.test(lead)) {
    return "";
  }

  let cleaned = raw;
  const lower = cleaned.toLowerCase();
  const markerIdx = lower.indexOf(CONTROL_FENCE_MARKER);
  if (markerIdx !== -1) {
    cleaned = cleaned.slice(0, markerIdx);
  } else {
    cleaned = cleaned.replace(PARTIAL_CONTROL_FENCE_RE, "");
  }

  return cleaned.trimEnd();
}

const LEADING_EXPLICIT_MENTION_RE = /^\s*(@[A-Za-z0-9_-]+)(?:[:,\s]+([\s\S]*))?$/;
const HUMAN_QUOTE_RE =
  /^(?:@[A-Za-z0-9_-]+\r?\n\r?\n)?((?:> \[@([A-Za-z0-9_-]+)\]:\r?\n)(?:> .*(?:\r?\n|$))*)\r?\n*([\s\S]*)$/;

export function formatQuotedReplyPrompt(
  replyText: string,
  quote: { authorId: string; authorLabel: string; text: string },
  options?: { routeToQuotedAgent?: boolean },
): string {
  const normalizedQuote = quote.text
    .replace(/\r\n/g, "\n")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
  const quotedLines = normalizedQuote
    .split("\n")
    .map((line) => `> ${line}`)
    .join("\n");
  const blockquote = `> [@${quote.authorId}]:\n${quotedLines}`;

  const trimmedReply = replyText.trim();
  const explicit = LEADING_EXPLICIT_MENTION_RE.exec(trimmedReply);
  if (explicit) {
    const mention = explicit[1];
    const rest = (explicit[2] ?? "").trim();
    return rest ? `${mention}\n\n${blockquote}\n\n${rest}` : `${mention}\n\n${blockquote}`;
  }

  if (options?.routeToQuotedAgent && quote.authorId) {
    return trimmedReply
      ? `@${quote.authorId}\n\n${blockquote}\n\n${trimmedReply}`
      : `@${quote.authorId}\n\n${blockquote}`;
  }

  return trimmedReply ? `${blockquote}\n\n${trimmedReply}` : blockquote;
}

export function parseHumanQuotedMessage(
  content: string,
): { quoteAuthor: string | null; quoteText: string; body: string } | null {
  const match = HUMAN_QUOTE_RE.exec(content.trim());
  if (!match) {
    return null;
  }
  const rawBlock = match[1] ?? "";
  const quoteAuthor = match[2] ?? null;
  const body = (match[3] ?? "").trim();
  const lines = rawBlock.replace(/\r\n/g, "\n").trimEnd().split("\n");
  const quoteText = lines
    .slice(1)
    .map((line) => line.replace(/^> ?/, ""))
    .join("\n")
    .trim();
  if (!quoteText) {
    return null;
  }
  return { quoteAuthor, quoteText, body };
}

const IMAGE_MARKER_LINE_RE = /^\[Image:\s*([^\]\r\n]+?)\]\s*$/;
const TOOL_VIEW_IMAGE_RE = /^\[Tool:\s*view_image\s*·\s*OK\]\s*Inspected image\s+(.+?)\s+\(/;

export function extractMessageImages(content: string): { text: string; images: string[] } {
  const images: string[] = [];
  const keptLines: string[] = [];
  for (const line of content.split(/\r?\n/)) {
    const match = IMAGE_MARKER_LINE_RE.exec(line);
    if (match && match[1]?.trim()) {
      images.push(match[1].trim());
    } else {
      keptLines.push(line);
    }
  }
  return {
    text: keptLines.join("\n").trim(),
    images,
  };
}

export function extractToolInspectedImage(content: string): string | null {
  const firstLine = content.split(/\r?\n/)[0] ?? "";
  const match = TOOL_VIEW_IMAGE_RE.exec(firstLine);
  return match && match[1]?.trim() ? match[1].trim() : null;
}

const IMAGE_EXT_RE = /\.(png|jpe?g|webp|gif)$/i;

function isImageFile(file: File): boolean {
  if (file.type && file.type.startsWith("image/")) {
    return true;
  }
  return IMAGE_EXT_RE.test(file.name);
}

/**
 * Extract unique image File objects from a drag-and-drop or clipboard DataTransfer.
 * Checks both `dt.files` and `dt.items` (needed for Windows Win+V / Ctrl+V screenshots).
 */
export function extractImageFilesFromDataTransfer(
  dt: DataTransfer | null | undefined,
): File[] {
  if (!dt) {
    return [];
  }
  const results: File[] = [];
  const seen = new Set<string>();
  const pushIfImage = (file: File | null | undefined) => {
    if (!file || !isImageFile(file)) {
      return;
    }
    const key = `${file.name}::${file.size}::${file.type}`;
    if (seen.has(key)) {
      return;
    }
    seen.add(key);
    results.push(file);
  };

  if (dt.files && dt.files.length > 0) {
    for (let i = 0; i < dt.files.length; i += 1) {
      pushIfImage(dt.files[i]);
    }
  }
  if (dt.items && dt.items.length > 0) {
    for (let i = 0; i < dt.items.length; i += 1) {
      const item = dt.items[i];
      if (item && item.kind === "file") {
        pushIfImage(item.getAsFile());
      }
    }
  }
  return results;
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  try {
    if (
      typeof navigator !== "undefined" &&
      navigator.clipboard &&
      typeof navigator.clipboard.writeText === "function"
    ) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch {
    // Fall back to execCommand below in restricted webviews.
  }

  if (typeof document === "undefined") {
    return false;
  }
  const textarea = document.createElement("textarea");
  textarea.value = text;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  textarea.style.pointerEvents = "none";
  document.body.appendChild(textarea);
  textarea.select();
  try {
    return document.execCommand("copy");
  } catch {
    return false;
  } finally {
    document.body.removeChild(textarea);
  }
}
