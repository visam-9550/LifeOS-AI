import { describe, expect, it } from "vitest";
import { parseSse, type SseFrame } from "@/services/sse";

function streamOf(chunks: string[]): ReadableStream<Uint8Array> {
  const enc = new TextEncoder();
  return new ReadableStream({
    start(controller) {
      chunks.forEach((c) => controller.enqueue(enc.encode(c)));
      controller.close();
    },
  });
}

async function collect(chunks: string[]): Promise<SseFrame[]> {
  const out: SseFrame[] = [];
  for await (const f of parseSse(streamOf(chunks))) out.push(f);
  return out;
}

describe("parseSse", () => {
  it("parses event + data frames", async () => {
    const frames = await collect(['event: token\ndata: {"text":"Hi"}\n\n', 'event: done\ndata: {"ok":true}\n\n']);
    expect(frames).toEqual([
      { event: "token", data: '{"text":"Hi"}' },
      { event: "done", data: '{"ok":true}' },
    ]);
  });

  it("reassembles frames split across chunk boundaries (and mid-codepoint chunks)", async () => {
    const frames = await collect(['event: tok', 'en\ndata: {"text":"₹', '250"}\n', '\n']);
    expect(frames).toEqual([{ event: "token", data: '{"text":"₹250"}' }]);
  });

  it("handles CRLF, comments and multi-line data", async () => {
    const frames = await collect([": heartbeat\r\n\r\nevent: x\r\ndata: a\r\ndata: b\r\n\r\n"]);
    expect(frames).toEqual([{ event: "x", data: "a\nb" }]);
  });

  it("defaults the event name to 'message' and emits a trailing frame without blank line", async () => {
    const frames = await collect(["data: tail"]);
    expect(frames).toEqual([{ event: "message", data: "tail" }]);
  });
});
