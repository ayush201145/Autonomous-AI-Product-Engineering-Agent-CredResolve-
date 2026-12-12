import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";

const mockUser = {
  id: 2,
  org_id: 1,
  email: "pm@credresolve.local",
  full_name: "Priya Nair (Product Manager)",
  role: "product_manager",
  permissions: ["requests:create", "requests:read", "conversations:write", "prds:read", "prds:approve", "conflicts:resolve", "issues:read"],
  is_active: true,
  created_at: "2026-12-12T10:00:00Z",
};

describe("ResolveOps Frontend", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  it("renders login screen when unauthenticated and allows demo role quick-fill", () => {
    render(<App />);
    expect(screen.getByText("ResolveOps")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Sign In" }).length).toBeGreaterThanOrEqual(1);
    const engBtn = screen.getByText("Senior Engineer");
    fireEvent.click(engBtn);
    expect(screen.getByDisplayValue("eng@credresolve.local")).toBeInTheDocument();
  });

  it("renders dashboard KPIs and Scenario Lab when authenticated", async () => {
    localStorage.setItem("resolveops_token", "fake-jwt");
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) {
        return new Response(JSON.stringify(mockUser), { status: 200 });
      }
      if (url.endsWith("/dashboard/summary")) {
        return new Response(
          JSON.stringify({
            counts: {
              open_requests: 3,
              bugs: 2,
              feature_requests: 1,
              pending_approvals: 2,
              under_investigation_or_escalated: 1,
              resolved_issues: 4,
              open_conflicts: 1,
              prds: 1,
              conversations: 3,
            },
            ai_telemetry: {
              total_agent_runs: 7,
              prompt_tokens: 1200,
              completion_tokens: 340,
              estimated_cost_usd: 0.0,
              avg_latency_ms: 14,
            },
            recent_activity: [],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/scenarios")) {
        return new Response(
          JSON.stringify({
            scenarios: [
              {
                id: "scenario_1",
                title: "Scenario 1: Ambiguous Bug",
                description: "Dashboard mismatch",
                turns: [{ content: "The collection dashboard is showing incorrect numbers." }],
              },
            ],
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ items: [] }), { status: 200 });
    });

    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Engineering Operations Dashboard")).toBeInTheDocument();
    });
    expect(screen.getByText("Open Requests")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Scenario Lab"));
    await waitFor(() => {
      expect(screen.getByText("Scenario 1: Ambiguous Bug")).toBeInTheDocument();
    });
  });
});
