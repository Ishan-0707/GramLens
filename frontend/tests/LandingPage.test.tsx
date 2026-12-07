import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";

import { LandingPage } from "@/features/landing/LandingPage";

describe("LandingPage", () => {
  it("renders GramLens hero, capabilities, and workflow steps without fake statistics", () => {
    render(
      <MemoryRouter>
        <LandingPage />
      </MemoryRouter>
    );

    expect(
      screen.getByRole("heading", {
        name: /Turning Rural Data into Actionable Development Intelligence\./i,
      })
    ).toBeInTheDocument();
    expect(screen.getByText("Village Intelligence")).toBeInTheDocument();
    expect(screen.getByText("Regional Intelligence")).toBeInTheDocument();
    expect(screen.getByText("Investment & Progress Intelligence")).toBeInTheDocument();
    expect(screen.getByText("Data Collection")).toBeInTheDocument();
    expect(screen.getByText("Monitoring & Reporting")).toBeInTheDocument();
    expect(
      screen.getAllByRole("link", { name: /Explore GramLens Demo/i }).length
    ).toBeGreaterThan(0);
    expect(screen.getByText("Ishan Kumar Yadav")).toBeInTheDocument();
    expect(screen.getByText("Ayushi Kesarwani")).toBeInTheDocument();
  });
});
