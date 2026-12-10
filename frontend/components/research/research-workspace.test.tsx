import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ResearchWorkspace } from "@/components/research/research-workspace";
import { compareOptions, getReport, getResearchStatus, listReports, runResearch } from "@/services/research";
import type { ResearchReport } from "@/types/research";

// Radix Switch measures itself; jsdom has no ResizeObserver.
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver;

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, replace: vi.fn() }) }));
vi.mock("sonner", () => ({ toast: { success: vi.fn(), error: vi.fn() } }));
vi.mock("@/services/research", () => ({
  getResearchStatus: vi.fn(), runResearch: vi.fn(), compareOptions: vi.fn(), readPage: vi.fn(), listReports: vi.fn(), getReport: vi.fn(), deleteReport: vi.fn(),
}));

const ID = "6b0c2fea21455813b2e56226";
const report = (over: Partial<ResearchReport> = {}): ResearchReport => ({
  id: ID, kind: "research", question: "What is new in batteries?", title: "Battery progress in 2026",
  summary: "Prototypes pass 1,000 cycles [1]. Costs remain high [2].", key_points: ["Dendrites are the main failure mode [1]"],
  sections: [{ heading: "Where things stand", body: "- Pilot lines started [2]\n- Mass production is planned" }], comparison: null,
  caveats: ["Most figures are from lab tests."], follow_ups: ["Which carmakers will use them?"],
  sources: [
    { n: 1, url: "https://news.mit.edu/a", title: "MIT News", domain: "news.mit.edu", snippet: "Dendrites", published: null, cited: true },
    { n: 2, url: "https://example.org/b", title: "Industry report", domain: "example.org", snippet: "", published: "2026-11-01", cited: true },
    { n: 3, url: "https://other.example/c", title: "Unused", domain: "other.example", snippet: "", published: null, cited: false },
  ],
  queries: ["battery progress"], depth: "standard", provider: "openai", searches_failed: 0, created_at: "2026-11-29T10:00:00Z", ...over,
});

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(getResearchStatus).mockResolvedValue({ available: true, provider: "openai", note: "Searches the web live." });
  vi.mocked(listReports).mockResolvedValue({ items: [], total: 0 });
});

describe("ResearchWorkspace", () => {
  it("explains how to set research up when no search provider is configured", async () => {
    vi.mocked(getResearchStatus).mockResolvedValue({ available: false, provider: null, note: "Add OPENAI_API_KEY or TAVILY_API_KEY." });
    render(<ResearchWorkspace />);
    expect(await screen.findByText("Web research isn't set up yet")).toBeInTheDocument();
    expect(screen.getByText("Add OPENAI_API_KEY or TAVILY_API_KEY.")).toBeInTheDocument();
  });

  it("runs a research question with the chosen depth and opens the saved report", async () => {
    vi.mocked(runResearch).mockResolvedValue(report());
    const user = userEvent.setup();
    render(<ResearchWorkspace />);
    await user.type(await screen.findByLabelText("Question"), "What is new in batteries?");
    await user.click(screen.getByRole("radio", { name: /In-depth/ }));
    await user.click(screen.getByRole("switch", { name: "Only recent sources" }));
    await user.click(screen.getByRole("button", { name: "Research" }));
    expect(runResearch).toHaveBeenCalledWith("What is new in batteries?", "deep", 30);
    expect(push).toHaveBeenCalledWith(`/research/${ID}`);
  });

  it("shows a report with citations that point to its sources", async () => {
    vi.mocked(getReport).mockResolvedValue(report());
    render(<ResearchWorkspace reportId={ID} />);
    expect(await screen.findByRole("heading", { name: "Battery progress in 2026" })).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Source 1: MIT News" })[0]).toHaveAttribute("href", "#source-1");
    const sources = screen.getByRole("region", { name: /Sources/ });
    const link = within(sources).getByRole("link", { name: /MIT News/ });
    expect(link).toHaveAttribute("href", "https://news.mit.edu/a");
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(screen.getByText("Also searched (1)")).toBeInTheDocument();
    expect(screen.getByText("Most figures are from lab tests.")).toBeInTheDocument();
  });

  it("compares options typed with 'vs' and shows the table", async () => {
    const compared = report({
      kind: "comparison", title: "Kindle vs Kobo", summary: "Both are good [1].", key_points: [], sections: [],
      comparison: { criteria: ["Price", "Battery"], rows: [{ option: "Kindle", cells: ["$160 [1]", "10 weeks [2]"] }, { option: "Kobo", cells: ["$140 [2]", "Not found"] }], verdict: "Kobo for EPUB [2]." },
    });
    vi.mocked(compareOptions).mockResolvedValue(compared);
    vi.mocked(getReport).mockResolvedValue(compared);
    const user = userEvent.setup();
    const { rerender } = render(<ResearchWorkspace />);
    await user.click(await screen.findByRole("tab", { name: /Compare/ }));
    await user.type(screen.getByLabelText("Compare"), "Kindle vs Kobo");
    await user.type(screen.getByLabelText(/^On/), "price, battery");
    await user.click(screen.getByRole("button", { name: "Compare" }));
    expect(compareOptions).toHaveBeenCalledWith(["Kindle", "Kobo"], ["price", "battery"], "");
    rerender(<ResearchWorkspace reportId={ID} />);
    const table = await screen.findByRole("table");
    expect(within(table).getByRole("columnheader", { name: "Kobo" })).toBeInTheDocument();
    expect(within(table).getByRole("rowheader", { name: "Battery" })).toBeInTheDocument();
    expect(within(table).getByText("Not found")).toBeInTheDocument();
    expect(screen.getByText("Which to choose")).toBeInTheDocument();
  });

  it("asks for two options before comparing", async () => {
    const user = userEvent.setup();
    render(<ResearchWorkspace />);
    await user.click(await screen.findByRole("tab", { name: /Compare/ }));
    await user.type(screen.getByLabelText("Compare"), "Kindle");
    await user.click(screen.getByRole("button", { name: "Compare" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Name at least two different things");
    expect(compareOptions).not.toHaveBeenCalled();
  });

  it("moves a pasted link to the Read a link tab", async () => {
    const user = userEvent.setup();
    render(<ResearchWorkspace />);
    await user.type(await screen.findByLabelText("Question"), "https://example.com/article");
    await user.click(screen.getByRole("button", { name: "Research" }));
    expect(screen.getByRole("tab", { name: /Read a link/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByLabelText("Link")).toHaveValue("https://example.com/article");
    expect(runResearch).not.toHaveBeenCalled();
  });
});
