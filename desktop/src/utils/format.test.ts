import { describe, expect, it } from "vitest";
import { sanitizeStreamingPreview } from "./format";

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
