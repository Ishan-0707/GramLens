import * as React from "react";
import {
  Activity,
  AlertTriangle,
  Bell,
  Building2,
  CalendarRange,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  FileBarChart,
  GitCompare,
  Home,
  Layers,
  LayoutDashboard,
  Lightbulb,
  LogOut,
  Map,
  Menu,
  Route as RouteIcon,
  ScrollText,
  Settings,
  Users,
  Wallet,
  X,
} from "lucide-react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";

import { BrandMark } from "@/components/layout/BrandMark";
import { StatusIndicator, type IndicatorTone } from "@/components/shared/StatusIndicator";
import { ThemeToggle } from "@/components/shared/ThemeToggle";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Separator } from "@/components/ui/separator";
import { useAuth } from "@/contexts/auth-context";
import { useSystemStatus } from "@/hooks/useHealthStatus";
import { cn } from "@/lib/utils";
import { SIDEBAR_NAV_ITEMS, type NavGroup, type SidebarNavItem } from "@/types/navigation";

const ICON_MAP: Record<SidebarNavItem["iconName"], React.ComponentType<{ className?: string }>> = {
  "layout-dashboard": LayoutDashboard,
  map: Map,
  home: Home,
  layers: Layers,
  "clipboard-check": ClipboardCheck,
  route: RouteIcon,
  "alert-triangle": AlertTriangle,
  lightbulb: Lightbulb,
  "git-compare": GitCompare,
  wallet: Wallet,
  "calendar-range": CalendarRange,
  activity: Activity,
  "file-bar-chart": FileBarChart,
  users: Users,
  "building-2": Building2,
  "scroll-text": ScrollText,
  settings: Settings,
};

const NAV_GROUPS: NavGroup[] = ["Explore", "Assess", "Plan", "Deliver", "Admin"];

function resolvePageMeta(pathname: string): { title: string; breadcrumb: string } {
  const matched = SIDEBAR_NAV_ITEMS.find((item) => item.path === pathname);
  if (matched) {
    return { title: matched.label, breadcrumb: `Workspace / ${matched.group} / ${matched.label}` };
  }
  return { title: "Workspace", breadcrumb: "Workspace / Overview" };
}

function getInitials(name: string, email: string): string {
  const source = name.trim() || email.trim();
  const parts = source.split(/[\s@._-]+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

export function AppShell() {
  const [collapsed, setCollapsed] = React.useState(false);
  const [mobileDrawerOpen, setMobileDrawerOpen] = React.useState(false);
  const workspaceMainRef = React.useRef<HTMLElement>(null);
  const location = useLocation();
  const navigate = useNavigate();

  React.useLayoutEffect(() => {
    if (window.scrollY !== 0) {
      window.scrollTo(0, 0);
    }

    const workspaceMain = workspaceMainRef.current;
    if (!workspaceMain) {
      return;
    }

    const scrollRegions = [workspaceMain, ...workspaceMain.querySelectorAll<HTMLElement>("*")];
    scrollRegions.forEach((region) => {
      region.scrollTop = 0;
    });

    if (location.hash) {
      const target = document.getElementById(location.hash.slice(1));
      if (target && workspaceMain.contains(target)) {
        target.scrollIntoView({ block: "start", behavior: "auto" });
      }
    }
  }, [location.pathname, location.hash]);

  const { user, hasPermission, signOut } = useAuth();
  const { data: systemStatus, isLoading, isError } = useSystemStatus();

  const pageMeta = resolvePageMeta(location.pathname);
  const isPublicDemo = user?.roles.some((role) => role.name === "public_demo") ?? false;

  let backendTone: IndicatorTone = "neutral";
  let backendLabel = "Checking API...";
  if (isLoading) {
    backendTone = "info";
    backendLabel = "Connecting...";
  } else if (isError || !systemStatus) {
    backendTone = "unavailable";
    backendLabel = "API Offline";
  } else if (systemStatus.status === "ok") {
    backendTone = "healthy";
    backendLabel = "API & PostGIS Ready";
  } else {
    backendTone = "warning";
    backendLabel = "API Degraded";
  }

  const visibleNavItems = React.useMemo(
    () =>
      SIDEBAR_NAV_ITEMS.filter((item) => {
        if (!item.requiredPermissions || item.requiredPermissions.length === 0) {
          return true;
        }
        return item.requiredPermissions.every((perm) => hasPermission(perm));
      }),
    [hasPermission]
  );

  const primaryRole = user?.roles[0]?.display_name ?? "Viewer";
  const displayName = user?.full_name || user?.email || "Authenticated User";
  const initials = getInitials(user?.full_name ?? "", user?.email ?? "GL");

  const handleLogout = async () => {
    await signOut();
    navigate("/login", { replace: true });
  };

  const renderSidebarLinks = (isCollapsed: boolean, onNavigate?: () => void) => (
    <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-2.5 py-4">
      {NAV_GROUPS.map((group) => {
        const items = visibleNavItems.filter((item) => item.group === group);
        if (items.length === 0) {
          return null;
        }
        return (
          <div key={group}>
            {!isCollapsed ? (
              <p className="mb-1.5 px-2.5 text-[10px] font-semibold uppercase tracking-wider text-muted-foreground">
                {group}
              </p>
            ) : (
              <Separator className="my-2" />
            )}
            <ul className="space-y-0.5">
              {items.map((item) => {
                const Icon = ICON_MAP[item.iconName];
                return (
                  <li key={item.key}>
                    <NavLink
                      to={item.path}
                      end={item.path === "/app"}
                      onClick={onNavigate}
                      title={isCollapsed ? `${item.label} (Phase ${item.targetPhase})` : undefined}
                      className={({ isActive }) =>
                        cn(
                          "group flex items-center justify-between rounded-md px-2.5 py-2 text-xs font-medium transition-colors",
                          isActive
                            ? "bg-primary/10 text-primary"
                            : "text-muted-foreground hover:bg-muted hover:text-foreground",
                          !item.availableInCurrentPhase && !isActive && "opacity-75"
                        )
                      }
                    >
                      <span className="flex min-w-0 items-center gap-2.5">
                        <Icon className="h-4 w-4 shrink-0" />
                        {!isCollapsed ? <span className="truncate">{item.label}</span> : null}
                      </span>
                      {!isCollapsed && !item.availableInCurrentPhase ? (
                        <span className="tabular-nums-mono ml-2 shrink-0 rounded border border-border px-1 py-0.2 text-[10px] text-muted-foreground">
                          P{item.targetPhase}
                        </span>
                      ) : null}
                    </NavLink>
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </div>
  );

  return (
    <div className="gl-app-shell flex min-h-0 overflow-hidden bg-background text-foreground">
      {/* Desktop Collapsible Rail */}
      <aside
        className={cn(
          "hidden min-h-0 border-r border-border/80 bg-card/95 backdrop-blur-xl transition-[width] duration-200 lg:flex lg:flex-col",
          collapsed ? "w-16" : "w-[248px]"
        )}
      >
        <div className="flex h-14 items-center justify-between border-b border-border px-3">
          {!collapsed ? (
            <Link to="/" aria-label="Return to landing page">
              <BrandMark />
            </Link>
          ) : (
            <Link to="/" aria-label="Return to landing page" className="mx-auto">
              <div className="flex h-8 w-8 items-center justify-center rounded-md bg-primary text-xs font-semibold text-primary-foreground">
                GL
              </div>
            </Link>
          )}
          <Button
            type="button"
            variant="ghost"
            size="icon"
            className="h-7 w-7 shrink-0"
            onClick={() => setCollapsed((prev) => !prev)}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronLeft className="h-4 w-4" />}
          </Button>
        </div>

        {renderSidebarLinks(collapsed)}

        <div className="border-t border-border p-3">
          {!collapsed ? (
            <div className="rounded-md bg-muted/60 px-2.5 py-2 text-[11px] text-muted-foreground">
              <div className="font-medium text-foreground">Pilot District</div>
              <div className="tabular-nums-mono mt-0.5">Khordha, Odisha (LGD 386)</div>
            </div>
          ) : (
            <div className="text-center text-[10px] font-semibold text-muted-foreground">P6</div>
          )}
        </div>
      </aside>

      {/* Mobile Slide-Over Drawer */}
      {mobileDrawerOpen ? (
        <div className="fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-950/50"
            onClick={() => setMobileDrawerOpen(false)}
            aria-hidden="true"
          />
          <aside className="relative z-10 flex w-64 flex-col border-r border-border bg-card">
            <div className="flex h-14 items-center justify-between border-b border-border px-3">
              <Link to="/" onClick={() => setMobileDrawerOpen(false)}>
                <BrandMark />
              </Link>
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label="Close navigation drawer"
                onClick={() => setMobileDrawerOpen(false)}
              >
                <X className="h-4 w-4" />
              </Button>
            </div>
            {renderSidebarLinks(false, () => setMobileDrawerOpen(false))}
          </aside>
        </div>
      ) : null}

      {/* Main Content Area */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
        <header className="z-30 flex h-16 shrink-0 items-center justify-between gap-3 border-b border-border/80 bg-card/90 px-4 backdrop-blur-xl sm:px-6">
          <div className="flex min-w-0 items-center gap-3">
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="lg:hidden"
              aria-label="Open navigation menu"
              onClick={() => setMobileDrawerOpen(true)}
            >
              <Menu className="h-4 w-4" />
            </Button>
            <div className="min-w-0">
              <p className="hidden truncate text-[11px] text-muted-foreground sm:block">
                {pageMeta.breadcrumb}
              </p>
              <h1 className="truncate text-sm font-semibold sm:text-base">{pageMeta.title}</h1>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <StatusIndicator tone={backendTone} label={backendLabel} pulse={backendTone === "healthy"} />

            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="ghost" size="icon" aria-label="Notifications">
                  <Bell className="h-4 w-4" />
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-72">
                <DropdownMenuLabel>System Notifications</DropdownMenuLabel>
                <DropdownMenuSeparator />
                <div className="px-2.5 py-2 text-xs text-muted-foreground">
                  Authenticated workspace active. System health and route notifications are shown here.
                </div>
              </DropdownMenuContent>
            </DropdownMenu>

            <ThemeToggle />

            <Button variant="ghost" size="icon" asChild title="Profile & Settings">
              <Link to="/app/settings" aria-label="Profile & Settings">
                <Settings className="h-4 w-4" />
              </Link>
            </Button>

            <DropdownMenu>
              <DropdownMenuTrigger asChild>
                <Button variant="outline" size="sm" className="gap-2">
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-primary text-[10px] font-semibold text-primary-foreground">
                    {initials}
                  </span>
                  <span className="hidden max-w-[130px] truncate sm:inline">{displayName}</span>
                  <Badge variant="secondary" className="hidden md:inline-flex">
                    {primaryRole}
                  </Badge>
                </Button>
              </DropdownMenuTrigger>
              <DropdownMenuContent align="end" className="w-64">
                <DropdownMenuLabel>Signed-In Account</DropdownMenuLabel>
                <div className="px-2.5 pb-2 text-xs">
                  <div className="font-medium text-foreground">{displayName}</div>
                  <div className="truncate text-[11px] text-muted-foreground">{user?.email}</div>
                  <div className="mt-1.5 flex items-center gap-1.5">
                    <Badge variant="secondary">{primaryRole}</Badge>
                    <StatusIndicator
                      tone={user?.account_status === "active" ? "healthy" : "warning"}
                      label={user?.account_status ?? "active"}
                    />
                  </div>
                </div>
                <DropdownMenuSeparator />
                <DropdownMenuItem asChild>
                  <Link to="/app/settings">Profile &amp; Settings</Link>
                </DropdownMenuItem>
                <DropdownMenuSeparator />
                <DropdownMenuItem
                  onClick={() => void handleLogout()}
                  className="text-destructive focus:text-destructive"
                >
                  <LogOut className="h-3.5 w-3.5" />
                  Sign Out
                </DropdownMenuItem>
              </DropdownMenuContent>
            </DropdownMenu>
          </div>
        </header>

        <main
          ref={workspaceMainRef}
          className="gl-page min-h-0 flex-1 overflow-y-auto overscroll-y-contain p-4 sm:p-6 xl:p-8"
        >
          <div className="mx-auto max-w-[1440px]">
            {isPublicDemo ? (
              <div
                role="status"
                className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-300/70 bg-amber-50/70 px-3.5 py-2.5 text-xs text-amber-950 dark:border-amber-800/70 dark:bg-amber-950/30 dark:text-amber-100"
              >
                <span className="font-semibold">DEMO MODE — READ ONLY</span>
                <span>Khordha pilot data; modification actions are disabled.</span>
              </div>
            ) : null}
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}
