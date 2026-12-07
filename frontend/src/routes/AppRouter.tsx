import { lazy, Suspense } from "react";
import { ArrowLeft, Compass } from "lucide-react";
import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";

import { AppShell } from "@/components/layout/AppShell";
import { EmptyState } from "@/components/shared/EmptyState";
import { LoadingState } from "@/components/shared/LoadingState";
import { Button } from "@/components/ui/button";
import { ProtectedRoute } from "@/routes/ProtectedRoute";

const AuditLogsPage = lazy(() =>
  import("@/features/admin/AuditLogsPage").then(({ AuditLogsPage }) => ({
    default: AuditLogsPage,
  }))
);
const OrganizationsPage = lazy(() =>
  import("@/features/admin/OrganizationsPage").then(({ OrganizationsPage }) => ({
    default: OrganizationsPage,
  }))
);
const UsersManagementPage = lazy(() =>
  import("@/features/admin/UsersManagementPage").then(({ UsersManagementPage }) => ({
    default: UsersManagementPage,
  }))
);
const AccessibilityWorkspacePage = lazy(() =>
  import("@/features/accessibility/AccessibilityWorkspacePage").then(
    ({ AccessibilityWorkspacePage }) => ({ default: AccessibilityWorkspacePage })
  )
);
const DevelopersPage = lazy(() =>
  import("@/features/about/DevelopersPage").then(({ DevelopersPage }) => ({
    default: DevelopersPage,
  }))
);
const AssessmentWorkspacePage = lazy(() =>
  import("@/features/assessment/AssessmentWorkspacePage").then(
    ({ AssessmentWorkspacePage }) => ({ default: AssessmentWorkspacePage })
  )
);
const VillageProfileWorkspacePage = lazy(() =>
  import("@/features/assessment/VillageProfileWorkspacePage").then(
    ({ VillageProfileWorkspacePage }) => ({ default: VillageProfileWorkspacePage })
  )
);
const AuthPreviewPage = lazy(() =>
  import("@/features/auth/AuthPreviewPage").then(({ AuthPreviewPage }) => ({
    default: AuthPreviewPage,
  }))
);
const LoginPage = lazy(() =>
  import("@/features/auth/LoginPage").then(({ LoginPage }) => ({ default: LoginPage }))
);
const ResetPasswordPage = lazy(() =>
  import("@/features/auth/ResetPasswordPage").then(({ ResetPasswordPage }) => ({
    default: ResetPasswordPage,
  }))
);
const DashboardPage = lazy(() =>
  import("@/features/dashboard/DashboardPage").then(({ DashboardPage }) => ({
    default: DashboardPage,
  }))
);
const GapIntelligenceWorkspacePage = lazy(() =>
  import("@/features/gaps/GapIntelligenceWorkspacePage").then(
    ({ GapIntelligenceWorkspacePage }) => ({ default: GapIntelligenceWorkspacePage })
  )
);
const GeoWorkspacePage = lazy(() =>
  import("@/features/geo/GeoWorkspacePage").then(({ GeoWorkspacePage }) => ({
    default: GeoWorkspacePage,
  }))
);
const InfrastructureWorkspacePage = lazy(() =>
  import("@/features/infrastructure/InfrastructureWorkspacePage").then(
    ({ InfrastructureWorkspacePage }) => ({ default: InfrastructureWorkspacePage })
  )
);
const LandingPage = lazy(() =>
  import("@/features/landing/LandingPage").then(({ LandingPage }) => ({
    default: LandingPage,
  }))
);
const PlannedModulePage = lazy(() =>
  import("@/features/modules/PlannedModulePage").then(({ PlannedModulePage }) => ({
    default: PlannedModulePage,
  }))
);
const RecommendationsAndSimulationPage = lazy(() =>
  import("@/features/recommendations/RecommendationsAndSimulationPage").then(
    ({ RecommendationsAndSimulationPage }) => ({
      default: RecommendationsAndSimulationPage,
    })
  )
);
const SettingsPage = lazy(() =>
  import("@/features/settings/SettingsPage").then(({ SettingsPage }) => ({
    default: SettingsPage,
  }))
);
const MonitoringPage = lazy(() =>
  import("@/features/monitoring/MonitoringPage").then(({ MonitoringPage }) => ({
    default: MonitoringPage,
  }))
);
const BudgetPlanningPage = lazy(() =>
  import("@/features/planning/BudgetPlanningPage").then(({ BudgetPlanningPage }) => ({
    default: BudgetPlanningPage,
  }))
);
const DevelopmentRoadmapPage = lazy(() =>
  import("@/features/planning/DevelopmentRoadmapPage").then(({ DevelopmentRoadmapPage }) => ({
    default: DevelopmentRoadmapPage,
  }))
);
const ReportsPage = lazy(() =>
  import("@/features/reporting/ReportsPage").then(({ ReportsPage }) => ({
    default: ReportsPage,
  }))
);

function RouteLoadingFallback() {
  return (
    <div className="gl-page min-h-screen">
      <LoadingState rows={4} />
    </div>
  );
}

function NotFoundPage() {
  return (
    <div className="gl-page gl-grid flex min-h-screen items-center justify-center bg-background px-4">
      <div className="w-full max-w-md">
        <EmptyState
          icon={Compass}
          title="Page Not Found"
          description="The requested GramLens route does not exist."
          action={
            <Button asChild size="sm">
              <Link to="/">
                <ArrowLeft className="h-3.5 w-3.5" />
                Return Home
              </Link>
            </Button>
          }
        />
      </div>
    </div>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<LoginPage initialMode="login" />} />
      <Route path="/register" element={<Navigate to="/login" replace />} />
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/auth-preview" element={<AuthPreviewPage />} />

      <Route element={<ProtectedRoute />}>
        <Route path="/app" element={<AppShell />}>
          <Route index element={<DashboardPage />} />
          <Route element={<ProtectedRoute requiredPermissions={["geo:read"]} />}>
            <Route path="explore" element={<GeoWorkspacePage />} />
            <Route path="modules/geographic-intelligence" element={<GeoWorkspacePage />} />
          </Route>
          <Route element={<ProtectedRoute requiredPermissions={["infra:read"]} />}>
            <Route path="infrastructure" element={<InfrastructureWorkspacePage />} />
            <Route path="modules/infrastructure" element={<InfrastructureWorkspacePage />} />
          </Route>
          <Route element={<ProtectedRoute requiredPermissions={["assessment:read"]} />}>
            <Route path="assessments" element={<AssessmentWorkspacePage />} />
            <Route path="modules/assessments" element={<AssessmentWorkspacePage />} />
            <Route path="villages" element={<VillageProfileWorkspacePage />} />
            <Route path="modules/village-profiles" element={<VillageProfileWorkspacePage />} />
          </Route>
          <Route element={<ProtectedRoute requiredPermissions={["accessibility:read"]} />}>
            <Route path="accessibility" element={<AccessibilityWorkspacePage />} />
            <Route path="modules/accessibility" element={<AccessibilityWorkspacePage />} />
          </Route>
          <Route element={<ProtectedRoute requiredPermissions={["gap:read"]} />}>
            <Route path="gaps" element={<GapIntelligenceWorkspacePage />} />
            <Route path="modules/gap-analysis" element={<GapIntelligenceWorkspacePage />} />
          </Route>
          <Route element={<ProtectedRoute requiredPermissions={["recommendation:read"]} />}>
            <Route
              path="recommendations"
              element={<RecommendationsAndSimulationPage initialTab="overview" />}
            />
            <Route
              path="modules/recommendations"
              element={<RecommendationsAndSimulationPage initialTab="overview" />}
            />
            <Route
              path="simulations"
              element={<RecommendationsAndSimulationPage initialTab="simulation" />}
            />
            <Route
              path="modules/impact-simulation"
              element={<RecommendationsAndSimulationPage initialTab="simulation" />}
            />
          </Route>
          <Route element={<ProtectedRoute requiredPermissions={["planning:simulate"]} />}>
            <Route path="modules/budget-planning" element={<BudgetPlanningPage />} />
          </Route>
          <Route element={<ProtectedRoute requiredPermissions={["recommendation:read"]} />}>
            <Route path="modules/development-roadmap" element={<DevelopmentRoadmapPage />} />
          </Route>
          <Route path="modules/:slug" element={<PlannedModulePage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="developers" element={<DevelopersPage />} />
          <Route element={<ProtectedRoute requiredPermissions={["monitoring:read"]} />}>
            <Route path="monitoring" element={<MonitoringPage />} />
          </Route>
          <Route element={<ProtectedRoute requiredPermissions={["reports:read"]} />}>
            <Route path="reports" element={<ReportsPage />} />
          </Route>

          <Route element={<ProtectedRoute requiredPermissions={["users:read"]} />}>
            <Route path="admin/users" element={<UsersManagementPage />} />
          </Route>
          <Route element={<ProtectedRoute requiredPermissions={["orgs:read"]} />}>
            <Route path="admin/organizations" element={<OrganizationsPage />} />
          </Route>
          <Route element={<ProtectedRoute requiredPermissions={["audit:read"]} />}>
            <Route path="admin/audit-logs" element={<AuditLogsPage />} />
          </Route>
        </Route>
      </Route>

      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  );
}

export function AppRouter() {
  return (
    <BrowserRouter>
      <Suspense fallback={<RouteLoadingFallback />}>
        <AppRoutes />
      </Suspense>
    </BrowserRouter>
  );
}
