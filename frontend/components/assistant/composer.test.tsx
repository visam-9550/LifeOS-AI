import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Composer } from "@/components/assistant/composer";

describe("Composer", () => {
  it("sends on Enter and clears the input", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn().mockResolvedValue(null);
    render(<Composer onSend={onSend} />);
    const box = screen.getByLabelText("Message");
    await user.type(box, "Hello there{Enter}");
    expect(onSend).toHaveBeenCalledWith("Hello there");
    expect(box).toHaveValue("");
  });

  it("inserts a newline on Shift+Enter without sending", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<Composer onSend={onSend} />);
    const box = screen.getByLabelText("Message");
    await user.type(box, "line one{Shift>}{Enter}{/Shift}line two");
    expect(onSend).not.toHaveBeenCalled();
    expect(box).toHaveValue("line one\nline two");
  });

  it("rejects empty and whitespace-only messages", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<Composer onSend={onSend} />);
    expect(screen.getByRole("button", { name: "Send message" })).toBeDisabled();
    await user.type(screen.getByLabelText("Message"), "   {Enter}");
    expect(onSend).not.toHaveBeenCalled();
    expect(screen.getByRole("alert")).toHaveTextContent(/type a message/i);
  });

  it("is blocked while loading (no duplicate submits) and shows the busy state", async () => {
    const user = userEvent.setup();
    const onSend = vi.fn();
    render(<Composer onSend={onSend} loading />);
    await user.type(screen.getByLabelText("Message"), "again{Enter}");
    expect(onSend).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Send message" })).toBeDisabled();
  });

  it("keeps the text and shows the error when onSend rejects the message", async () => {
    const user = userEvent.setup();
    render(<Composer onSend={() => "Message must not be empty"} />);
    const box = screen.getByLabelText("Message");
    await user.type(box, "x{Enter}");
    expect(box).toHaveValue("x");
    expect(screen.getByRole("alert")).toHaveTextContent("Message must not be empty");
  });

  it("clears the input with the clear button", async () => {
    const user = userEvent.setup();
    render(<Composer onSend={vi.fn()} />);
    const box = screen.getByLabelText("Message");
    await user.type(box, "draft");
    await user.click(screen.getByRole("button", { name: "Clear input" }));
    expect(box).toHaveValue("");
  });
});
