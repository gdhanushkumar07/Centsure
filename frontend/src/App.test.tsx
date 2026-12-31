import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { StatusBadge } from "./components/StatusBadge";
import { formatBps, formatInrFromPaise } from "./lib/format";

beforeEach(() => {
  window.localStorage.clear();
  window.history.pushState({}, "", "/");
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/demo/personas")) {
        return new Response(
          JSON.stringify({
            personas: [
              {
                persona_id: "mehta_head",
                display_name: "Arjun Mehta",
                family_id: "fam_mehta",
                member_id: "mem_arjun",
                role: "head",
              },
              {
                persona_id: "iyer_head",
                display_name: "Ramesh Iyer",
                family_id: "fam_iyer",
                member_id: "mem_ramesh_iyer",
                role: "head",
              },
            ],
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/demo/login")) {
        return new Response(
          JSON.stringify({
            token: "tok-123",
            expires_at: 9999999999,
            persona_id: "mehta_head",
            display_name: "Arjun Mehta",
            member_id: "mem_arjun",
            role: "head",
          }),
          { status: 200 },
        );
      }
      if (url.endsWith("/health")) {
        return new Response(
          JSON.stringify({
            status: "ok",
            db: { status: "ok", engine: "sqlite" },
            rules: {
              status: "present_unverified",
              verified: false,
              verified_rules: 0,
              total_rules: 11,
              tax_year: "2026-27",
            },
            llm: {
              enabled: true,
              provider: "groq",
              model: "openai/gpt-oss-120b",
              api_key_configured: true,
              streaming: false,
            },
            public_demo: false,
          }),
          { status: 200 },
        );
      }
      if (url.includes("/overview")) {
        return new Response(
          JSON.stringify({
            total: { paise: 580000000, display: "₹58,00,000" },
            allocation: { fd: "43.10", mf: "48.28", bank: "8.62" },
            totals_by_kind: {
              fd: { paise: 250000000, display: "₹25,00,000" },
              mf: { paise: 280000000, display: "₹28,00,000" },
              bank: { paise: 50000000, display: "₹5,00,000" },
            },
            document_counts: { ready: 7 },
            open_conflicts: 0,
            holding_count: 7,
            calculation_trace: [],
            scope_note: "Tracked financial assets (bank, FD, mutual fund) only.",
          }),
          { status: 200 },
        );
      }
      return new Response("{}", { status: 200 });
    }),
  );
});

describe("Centsure Frontend", () => {
  it("formats Indian currency and basis points accurately", () => {
    expect(formatInrFromPaise(580000000)).toBe("₹58,00,000");
    expect(formatInrFromPaise(230750)).toBe("₹2,307.50");
    expect(formatInrFromPaise(923000)).toBe("₹9,230");
    expect(formatBps(710)).toBe("7.10%");
    expect(formatBps(null)).toBe("—");
  });

  it("renders status badges with text labels", () => {
    render(<StatusBadge status="NEEDS_INPUT" />);
    expect(screen.getByText("Needs input")).toBeInTheDocument();
  });

  it("renders vibrant LandingPage with interactive scenarios and checks", () => {
    render(<App />);
    expect(screen.getByText(/Every financial answer/i)).toBeInTheDocument();
    expect(screen.getByText("220 / 220")).toBeInTheDocument();
    expect(screen.getByText("0 / 52")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /Gift to spouse/i }));
    expect(screen.getByText(/No tax saving \(clubbed back\)/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Rule [r1]" }));
    expect(screen.getByText(/s\.202 \(IT Act, 2025\)/i)).toBeInTheDocument();
  });

  it("gates /app behind /login and lets user sign in as a demo persona", async () => {
    window.history.pushState({}, "", "/app");
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Enter Centsure Workspace")).toBeInTheDocument();
    });
    expect(screen.getByText("Arjun Mehta")).toBeInTheDocument();
    expect(screen.getByText("Ramesh Iyer")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Sign in & Open Workspace/i }));
    await waitFor(() => {
      expect(screen.getByText("₹58,00,000")).toBeInTheDocument();
    });
    expect(screen.getAllByText("43.10%").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByRole("button", { name: /Sign out/i })).toBeInTheDocument();
  });
});
