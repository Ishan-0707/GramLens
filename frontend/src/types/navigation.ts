export type NavGroup = "Explore" | "Assess" | "Plan" | "Deliver" | "Admin";

export interface SidebarNavItem {
  key: string;
  label: string;
  path: string;
  group: NavGroup;
  iconName:
    | "layout-dashboard"
    | "map"
    | "home"
    | "layers"
    | "clipboard-check"
    | "route"
    | "alert-triangle"
    | "lightbulb"
    | "git-compare"
    | "wallet"
    | "calendar-range"
    | "activity"
    | "file-bar-chart"
    | "users"
    | "building-2"
    | "scroll-text"
    | "settings";
  targetPhase: number;
  availableInCurrentPhase: boolean;
  requiredPermissions?: string[];
  intelligenceLevel: "foundation" | "village" | "regional" | "investment";
  summary: string;
}

export const SIDEBAR_NAV_ITEMS: SidebarNavItem[] = [
  {
    key: "overview",
    label: "Overview",
    path: "/app",
    group: "Explore",
    iconName: "layout-dashboard",
    targetPhase: 1,
    availableInCurrentPhase: true,
    intelligenceLevel: "foundation",
    summary: "Workspace overview, live API & PostGIS health, and intelligence module directory.",
  },
  {
    key: "geographic-intelligence",
    label: "Geographic Intelligence",
    path: "/app/explore",
    group: "Explore",
    iconName: "map",
    targetPhase: 3,
    availableInCurrentPhase: true,
    requiredPermissions: ["geo:read"],
    intelligenceLevel: "regional",
    summary: "Multi-layer MapLibre GL JS boundary, hierarchy, and LGD explorer.",
  },
  {
    key: "village-profiles",
    label: "Village Profiles",
    path: "/app/villages",
    group: "Explore",
    iconName: "home",
    targetPhase: 5,
    availableInCurrentPhase: true,
    requiredPermissions: ["assessment:read"],
    intelligenceLevel: "village",
    summary: "Seven-section village diagnostics, demographics, regional rollups, and Khordha readiness.",
  },
  {
    key: "infrastructure",
    label: "Infrastructure",
    path: "/app/infrastructure",
    group: "Assess",
    iconName: "layers",
    targetPhase: 4,
    availableInCurrentPhase: true,
    requiredPermissions: ["infra:read"],
    intelligenceLevel: "foundation",
    summary: "Extensible 10+ sector public asset registry, provenance, verification, and ingestion.",
  },
  {
    key: "assessments",
    label: "Assessments",
    path: "/app/assessments",
    group: "Assess",
    iconName: "clipboard-check",
    targetPhase: 5,
    availableInCurrentPhase: true,
    requiredPermissions: ["assessment:read"],
    intelligenceLevel: "village",
    summary: "Facility physical condition inspections, capacity tracking, and confidence verification.",
  },
  {
    key: "accessibility",
    label: "Accessibility",
    path: "/app/accessibility",
    group: "Assess",
    iconName: "route",
    targetPhase: 6,
    availableInCurrentPhase: true,
    requiredPermissions: ["accessibility:read"],
    intelligenceLevel: "regional",
    summary: "Road-network travel times, seasonal friction, isochrones, and E2SFCA coverage.",
  },
  {
    key: "gap-analysis",
    label: "Gap Intelligence",
    path: "/app/gaps",
    group: "Assess",
    iconName: "alert-triangle",
    targetPhase: 7,
    availableInCurrentPhase: true,
    requiredPermissions: ["gap:read"],
    intelligenceLevel: "regional",
    summary:
      "Automated detection and epistemic classification of missing, non-operational, poor-condition, under-capacity, and inaccessible services.",
  },
  {
    key: "recommendations",
    label: "Recommendations",
    path: "/app/recommendations",
    group: "Plan",
    iconName: "lightbulb",
    targetPhase: 8,
    availableInCurrentPhase: true,
    requiredPermissions: ["recommendation:read"],
    intelligenceLevel: "investment",
    summary: "Traceable New-vs.-Upgrade interventions and spatial site suitability analysis.",
  },
  {
    key: "impact-simulation",
    label: "Impact Simulation",
    path: "/app/simulations",
    group: "Plan",
    iconName: "git-compare",
    targetPhase: 8,
    availableInCurrentPhase: true,
    requiredPermissions: ["recommendation:read"],
    intelligenceLevel: "investment",
    summary: "Side-by-side counterfactual scenario comparison before capital commitment.",
  },
  {
    key: "budget-planning",
    label: "Budget Planning",
    path: "/app/modules/budget-planning",
    group: "Plan",
    iconName: "wallet",
    targetPhase: 9,
    availableInCurrentPhase: true,
    requiredPermissions: ["planning:simulate"],
    intelligenceLevel: "investment",
    summary: "Evidence-aware budget-constrained optimization of mutually exclusive interventions.",
  },
  {
    key: "development-roadmap",
    label: "Development Roadmap",
    path: "/app/modules/development-roadmap",
    group: "Plan",
    iconName: "calendar-range",
    targetPhase: 9,
    availableInCurrentPhase: true,
    requiredPermissions: ["recommendation:read"],
    intelligenceLevel: "investment",
    summary:
      "Multi-year project scheduling, source-backed durations, dependencies, annual budgets, conflict detection, and implementation progress.",
  },
  {
    key: "project-monitoring",
    label: "Project Monitoring",
    path: "/app/monitoring",
    group: "Deliver",
    iconName: "activity",
    targetPhase: 10,
    availableInCurrentPhase: true,
    requiredPermissions: ["monitoring:read"],
    intelligenceLevel: "investment",
    summary: "Evidence-based progress, data freshness, historical assessment tracking, and monitoring alerts.",
  },
  {
    key: "reports",
    label: "Reports",
    path: "/app/reports",
    group: "Deliver",
    iconName: "file-bar-chart",
    targetPhase: 10,
    availableInCurrentPhase: true,
    requiredPermissions: ["reports:read"],
    intelligenceLevel: "regional",
    summary: "Auditable village, GP, block and district reports with safe Excel exports.",
  },
  {
    key: "admin-users",
    label: "User Management",
    path: "/app/admin/users",
    group: "Admin",
    iconName: "users",
    targetPhase: 2,
    availableInCurrentPhase: true,
    requiredPermissions: ["users:read"],
    intelligenceLevel: "foundation",
    summary: "Directory, role assignments, and account status governance.",
  },
  {
    key: "admin-organizations",
    label: "Organizations",
    path: "/app/admin/organizations",
    group: "Admin",
    iconName: "building-2",
    targetPhase: 2,
    availableInCurrentPhase: true,
    requiredPermissions: ["orgs:read"],
    intelligenceLevel: "foundation",
    summary: "Administrative departments, district offices, and tenant workspaces.",
  },
  {
    key: "admin-audit-logs",
    label: "Audit Logs",
    path: "/app/admin/audit-logs",
    group: "Admin",
    iconName: "scroll-text",
    targetPhase: 2,
    availableInCurrentPhase: true,
    requiredPermissions: ["audit:read"],
    intelligenceLevel: "foundation",
    summary: "Immutable security and administrative mutation trail.",
  },
  {
    key: "settings",
    label: "Profile & Settings",
    path: "/app/settings",
    group: "Admin",
    iconName: "settings",
    targetPhase: 2,
    availableInCurrentPhase: true,
    intelligenceLevel: "foundation",
    summary: "Personal profile settings, role visibility, and system configuration.",
  },
  {
    key: "developers",
    label: "Development Team",
    path: "/app/developers",
    group: "Admin",
    iconName: "users",
    targetPhase: 1,
    availableInCurrentPhase: true,
    intelligenceLevel: "foundation",
    summary: "GramLens engineering contributors and project information.",
  },
];
