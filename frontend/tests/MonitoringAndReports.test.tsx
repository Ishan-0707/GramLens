import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { MonitoringPage } from "@/features/monitoring/MonitoringPage";
import { ReportsPage } from "@/features/reporting/ReportsPage";

const { summary, assessmentHistory, searchEntities, getReport, downloadExcel, downloadPdf } =
  vi.hoisted(() => ({
    summary: vi.fn(),
    assessmentHistory: vi.fn(),
    searchEntities: vi.fn(),
    getReport: vi.fn(),
    downloadExcel: vi.fn(),
    downloadPdf: vi.fn(),
  }));

vi.mock("@/services/monitoringService", () => ({
  monitoringService: {
    summary,
    assessmentHistory,
  },
}));

vi.mock("@/services/geoService", () => ({
  geoService: {
    searchEntities,
  },
}));

vi.mock("@/services/reportingService", () => ({
  reportingService: {
    get: getReport,
    downloadExcel,
    downloadPdf,
  },
}));

function renderWithQuery(ui: React.ReactNode) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>
  );
}

describe("Phase 10 Monitoring and Reports Workspaces", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    summary.mockResolvedValue({
      district: "All authorized districts",
      lgd_code: null,
      scope_counts: { district_count: 0, village_count: 0 },
      facilities: { total: 0, unverified_or_stale: 0 },
      population: {
        observation_count: 0,
        imported_population: null,
        households: null,
        reference_year_min: null,
        reference_year_max: null,
      },
      gap_status_counts: {
        confirmed_gap: 0,
        suspected_gap: 0,
        insufficient_data: 0,
        no_identified_gap: 0,
      },
      recommendations: { total: 0, insufficient_cost_data: 0 },
      historical_tracking: { latest_assessment_at: null, latest_gap_run_at: null },
      implementation_status: {
        status: "unable_to_verify",
        reason: "No authoritative intervention execution records are available.",
        allowed_states: ["unable_to_verify"],
      },
      alerts: [],
      limitations: ["Missing values are reported as null or unavailable, never as zero."],
    });
    assessmentHistory.mockResolvedValue({ items: [] });
    searchEntities.mockResolvedValue({ items: [], total: 0, page: 1, page_size: 100, has_next: false });
    getReport.mockResolvedValue({
      report_type: "District Development Report",
      scope: { level: "district", id: null, name: "All authorized districts", lgd_code: null },
      summary: { geographic_entities: 0, imported_population: null },
      evidence_and_limitations: ["Missing population and cost values remain unknown."],
    });
    downloadExcel.mockResolvedValue(undefined);
    downloadPdf.mockResolvedValue(undefined);
  });

  it("renders MonitoringPage safely with null population values and empty history", async () => {
    renderWithQuery(<MonitoringPage />);

    expect(await screen.findByText("Development Monitoring")).toBeInTheDocument();
    expect(screen.getByText("Evidence-based status for All authorized districts")).toBeInTheDocument();
    expect(screen.getAllByText("Unavailable").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("No assessment history runs recorded in scope.")).toBeInTheDocument();
  });

  it("renders ReportsPage, handles missing LGD cleanly, and surfaces export errors", async () => {
    downloadPdf.mockRejectedValueOnce(new Error("Export denied"));
    renderWithQuery(<ReportsPage />);

    expect(await screen.findByText("District Development Report", { selector: "h3" })).toBeInTheDocument();
    expect(screen.getByText("All authorized districts")).toBeInTheDocument();

    const pdfButtons = screen.getAllByRole("button", { name: "PDF" });
    fireEvent.click(pdfButtons[0]);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Could not export PDF report.");
    });
  });
});
