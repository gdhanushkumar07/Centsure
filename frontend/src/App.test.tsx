import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "./App";

describe("App", () => {
  it("renders the Centsure Phase 0 shell", () => {
    render(<App />);
    expect(screen.getByRole("heading", { name: "Centsure" })).toBeInTheDocument();
    expect(
      screen.getByText("Every financial answer. Backed by evidence."),
    ).toBeInTheDocument();
  });
});
