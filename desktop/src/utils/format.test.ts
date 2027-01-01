import { describe, expect, it } from "vitest";
import {
  formatQuotedReplyPrompt,
  parseHumanQuotedMessage,
  sanitizeStreamingPreview,
} from "./format";

describe("sanitizeStreamingPreview", () => {
  it("keeps free-form markdown while streaming", () => {
    expect(sanitizeStreamingPreview("## Judul\n\nHalo **dunia**")).toBe(
      "## Judul\n\nHalo **dunia**",
    );
  });

  it("strips a complete trailing noirch-control fenced block", () => {
    const raw =
      'Ini jawaban lengkap.\n\n```noirch-control\n{"action":"final","artifacts":[]}\n```';
    expect(sanitizeStreamingPreview(raw)).toBe("Ini jawaban lengkap.");
  });

  it("strips partial trailing noirch-control fence prefixes", () => {
    expect(sanitizeStreamingPreview("Jawaban akhir\n```noirch")).toBe("Jawaban akhir");
    expect(sanitizeStreamingPreview("Jawaban akhir\n```noirch-con")).toBe("Jawaban akhir");
    expect(sanitizeStreamingPreview("Jawaban akhir\n```")).toBe("Jawaban akhir");
  });

  it("hides legacy pure JSON payloads until completion", () => {
    expect(sanitizeStreamingPreview('{"reply":"Halo')).toBe("");
    expect(sanitizeStreamingPreview('```json\n{"reply":"Halo"}')).toBe("");
  });
});

describe("quote reply formatting & parsing", () => {
  const quote = {
    authorId: "critic",
    authorLabel: "Claude Opus 5.5 [Critic]",
    text: "IP tetap belum nol.\nCukup stylized saja.",
  };

  it("routes to quoted agent when no explicit @mention is present", () => {
    const formatted = formatQuotedReplyPrompt("Setuju, pakai stylized saja.", quote, {
      routeToQuotedAgent: true,
    });
    expect(formatted).toBe(
      "@critic\n\n> [@critic]:\n> IP tetap belum nol.\n> Cukup stylized saja.\n\nSetuju, pakai stylized saja.",
    );
    expect(parseHumanQuotedMessage(formatted)).toEqual({
      quoteAuthor: "critic",
      quoteText: "IP tetap belum nol.\nCukup stylized saja.",
      body: "Setuju, pakai stylized saja.",
    });
  });

  it("preserves explicit leading @mention before the quote block", () => {
    const formatted = formatQuotedReplyPrompt("@strategist coba cek poin ini", quote, {
      routeToQuotedAgent: true,
    });
    expect(formatted).toBe(
      "@strategist\n\n> [@critic]:\n> IP tetap belum nol.\n> Cukup stylized saja.\n\ncoba cek poin ini",
    );
  });

  it("omits @agent routing prefix for approval card feedback", () => {
    const formatted = formatQuotedReplyPrompt("Tolong perjelas bagian ini", quote, {
      routeToQuotedAgent: false,
    });
    expect(formatted).toBe(
      "> [@critic]:\n> IP tetap belum nol.\n> Cukup stylized saja.\n\nTolong perjelas bagian ini",
    );
  });

  it("returns null for ordinary messages without quote marker", () => {
    expect(parseHumanQuotedMessage("Halo biasa saja")).toBeNull();
  });
});
