import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { Badge, Sources, Timeline } from "@/components/execution";
import { Button } from "@/components/ui/button";
import type { Task } from "@/types/nexus";

afterEach(cleanup);

describe("execution surfaces", () => {
  it("renders status text with human-readable whitespace", () => {
    render(<Badge value="waiting_approval" />);
    expect(screen.getByText("waiting approval")).toBeTruthy();
  });

  it("shows source locations and blocks non-web source links", () => {
    render(<Sources citations={[
      { title: "Study", locator: "Page 3", text: "Field measurements", url: "https://example.com/paper" },
      { title: "Invalid link", url: "javascript:example" },
    ]} />);
    expect(screen.getByText("Page 3")).toBeTruthy();
    expect(screen.getByText("Field measurements")).toBeTruthy();
    expect(screen.getByText("Open source").getAttribute("href")).toBe("https://example.com/paper");
    expect(screen.getAllByText("Open source")).toHaveLength(1);
  });

  it("shows observable tool failures and their latency", () => {
    const task: Task = { id: "task", objective: "Read", status: "failed", plan: [], citations: [], created_at: "", workspace: "command" };
    render(<Timeline task={task} events={[{ id: 1, kind: "tool_failed", data: {
      message: "Search timed out", agent: "Research", latency_ms: 200,
    }, created_at: "" }]} />);
    expect(screen.getByText("Search timed out")).toBeTruthy();
    expect(screen.getByText("200 ms")).toBeTruthy();
  });
});

describe("button", () => {
  it("uses a native disabled button and passes through accessibility text", () => {
    render(<Button disabled aria-label="Submit task">Send</Button>);
    expect((screen.getByRole("button", { name: "Submit task" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
