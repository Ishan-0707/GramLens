import { fireEvent, render, screen } from "@testing-library/react";
import { MapPinOff } from "lucide-react";
import { describe, expect, it, vi } from "vitest";

import { DevelopmentTeamSection } from "@/components/shared/DevelopmentTeamSection";
import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { LoadingState } from "@/components/shared/LoadingState";
import { StatusIndicator } from "@/components/shared/StatusIndicator";
import { ThemeToggle } from "@/components/shared/ThemeToggle";
import { Button } from "@/components/ui/button";

describe("Design System Reusable Components", () => {
  it("renders StatusIndicator with expected tone label", () => {
    render(<StatusIndicator tone="healthy" label="API & PostGIS Ready" />);
    expect(screen.getByText("API & PostGIS Ready")).toBeInTheDocument();
  });

  it("renders LoadingState with accessible status role", () => {
    render(<LoadingState rows={2} />);
    expect(screen.getByRole("status", { name: /Loading content/i })).toBeInTheDocument();
  });

  it("renders EmptyState with icon, title, and description", () => {
    render(
      <EmptyState
        icon={MapPinOff}
        title="No Village Data"
        description="Data arrives in Phase 3."
      />
    );
    expect(screen.getByText("No Village Data")).toBeInTheDocument();
    expect(screen.getByText("Data arrives in Phase 3.")).toBeInTheDocument();
  });

  it("renders ErrorState and triggers retry callback", () => {
    const onRetry = vi.fn();
    render(<ErrorState message="Backend offline" code="NETWORK_UNREACHABLE" onRetry={onRetry} />);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.getByText("NETWORK_UNREACHABLE")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Retry/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("renders Button variants cleanly", () => {
    render(<Button variant="outline">Inspect</Button>);
    expect(screen.getByRole("button", { name: "Inspect" })).toBeInTheDocument();
  });

  it("shows Ayushi's frontend-specific developer description", () => {
    render(<DevelopmentTeamSection />);

    expect(screen.getByText("Ayushi Kesarwani")).toBeInTheDocument();
    expect(screen.getByText("Frontend Developer")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Develops GramLens's user-facing experience, bringing its features to life through clean interfaces, intuitive navigation, responsive page designs and interactive data visualizations."
      )
    ).toBeInTheDocument();
  });

  it("switches the active theme at runtime", () => {
    document.documentElement.classList.remove("dark");
    render(<ThemeToggle />);

    fireEvent.click(screen.getByRole("button", { name: "Switch to dark mode" }));
    expect(document.documentElement).toHaveClass("dark");

    fireEvent.click(screen.getByRole("button", { name: "Switch to light mode" }));
    expect(document.documentElement).not.toHaveClass("dark");
  });
});
