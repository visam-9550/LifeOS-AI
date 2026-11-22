import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { DocumentsTab } from "@/components/learning/documents-tab";
import { uploadDocument } from "@/services/learning-mentor";

vi.mock("@/services/learning-mentor", () => ({
  listDocuments: vi.fn(async () => ({ items: [], note: "Your documents are private to you." })),
  uploadDocument: vi.fn(), deleteDocument: vi.fn(), reindexDocument: vi.fn(), searchDocuments: vi.fn(),
}));

describe("DocumentsTab", () => {
  it("rejects a PDF on the client without calling the API", async () => {
    render(<DocumentsTab />);
    await screen.findByText("No documents yet");
    const user = userEvent.setup({ applyAccept: false });
    await user.upload(screen.getByLabelText("Choose a document"), new File(["%PDF"], "paper.pdf", { type: "application/pdf" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/PDF is not supported/);
    expect(uploadDocument).not.toHaveBeenCalled();
  });
});
