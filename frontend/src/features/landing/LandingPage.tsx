import {
  ArrowRight,
  Building2,
  Compass,
  Database,
  GitBranch,
  Layers,
  MapPin,
  ShieldCheck,
  TrendingUp,
} from "lucide-react";
import { Link } from "react-router-dom";

import { PublicFooter } from "@/components/layout/PublicFooter";
import { PublicNavbar } from "@/components/layout/PublicNavbar";
import { DevelopmentTeamSection } from "@/components/shared/DevelopmentTeamSection";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

const WORKFLOW_STEPS = [
  {
    step: "01",
    title: "Data Collection",
    detail: "Anchor village hierarchies to LGD codes with explicit epistemic provenance.",
  },
  {
    step: "02",
    title: "Geographic Assessment",
    detail: "Evaluate facility condition, capacity, and road-network accessibility.",
  },
  {
    step: "03",
    title: "Gap Detection",
    detail: "Classify missing, under-capacity, dilapidated, and isolated services.",
  },
  {
    step: "04",
    title: "Development Recommendations",
    detail: "Compare greenfield construction against targeted facility upgrades.",
  },
  {
    step: "05",
    title: "Investment Planning",
    detail: "Optimize project portfolios within fiscal and equity constraints.",
  },
  {
    step: "06",
    title: "Monitoring & Reporting",
    detail: "Track progress, historical assessments, data quality and auditable reports.",
  },
];

export function LandingPage() {
  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <PublicNavbar />

      <main className="gl-page flex-1">
        {/* Hero Section */}
        <section id="overview" className="gl-grid border-b border-border bg-card/80">
          <div className="mx-auto grid max-w-6xl gap-10 px-4 py-14 sm:px-6 lg:grid-cols-12 lg:items-center lg:py-20">
            <div className="space-y-5 lg:col-span-7">
              <div className="inline-flex items-center gap-2 rounded-md border border-border bg-muted/60 px-2.5 py-1 text-xs font-medium text-muted-foreground">
                <span className="h-2 w-2 rounded-full bg-emerald-400" />
                Phase 10 &bull; Monitoring, Reporting &amp; Public Demo
              </div>
              <h1 className="text-3xl font-semibold tracking-tight text-foreground sm:text-4xl lg:text-[42px] lg:leading-[1.15]">
                Turning Rural Data into Actionable Development Intelligence.
              </h1>
              <p className="max-w-xl text-sm leading-relaxed text-muted-foreground sm:text-base">
                GramLens helps rural planners move beyond binary asset checklists to identify
                infrastructure gaps, evaluate road-network accessibility, compare interventions, and
                prioritize capital investments transparently.
              </p>
              <div className="flex flex-wrap items-center gap-3 pt-1">
                <Button size="lg" asChild>
                  <Link to="/login?demo=1">
                    Explore GramLens Demo
                    <ArrowRight className="h-4 w-4" />
                  </Link>
                </Button>
                <Button size="lg" variant="outline" asChild>
                  <Link to="/login">Authorized Sign In</Link>
                </Button>
              </div>
            </div>

            {/* Restrained Spatial Architecture Visual */}
            <div className="lg:col-span-5">
              <div className="gl-panel rounded-2xl p-4">
                <div className="flex items-center justify-between border-b border-border pb-2.5">
                  <span className="text-xs font-semibold text-foreground">
                    Geospatial Intelligence Stack
                  </span>
                  <Badge variant="secondary">Conceptual Schematic</Badge>
                </div>

                <div className="relative mt-3 overflow-hidden rounded-md border border-border bg-slate-950 p-4 text-slate-100">
                  <svg
                    viewBox="0 0 360 200"
                    className="h-44 w-full"
                    aria-label="Conceptual rural spatial network diagram"
                  >
                    <defs>
                      <pattern id="grid" width="24" height="24" patternUnits="userSpaceOnUse">
                        <path
                          d="M 24 0 L 0 0 0 24"
                          fill="none"
                          stroke="#1e293b"
                          strokeWidth="0.8"
                        />
                      </pattern>
                    </defs>
                    <rect width="360" height="200" fill="url(#grid)" />
                    {/* Conceptual village boundary polygons */}
                    <polygon
                      points="32,48 118,32 148,92 84,128 28,100"
                      fill="#0f766e"
                      fillOpacity="0.22"
                      stroke="#14b8a6"
                      strokeWidth="1.2"
                    />
                    <polygon
                      points="148,92 246,44 316,86 274,158 178,154"
                      fill="#0284c7"
                      fillOpacity="0.16"
                      stroke="#38bdf8"
                      strokeWidth="1.2"
                    />
                    <polygon
                      points="84,128 178,154 142,186 48,174"
                      fill="#d97706"
                      fillOpacity="0.15"
                      stroke="#f59e0b"
                      strokeWidth="1.1"
                    />
                    {/* Conceptual connectivity links */}
                    <path
                      d="M84,82 L198,98 L258,118"
                      fill="none"
                      stroke="#cbd5e1"
                      strokeWidth="1.5"
                      strokeDasharray="4 3"
                    />
                    <path d="M84,82 L114,154" fill="none" stroke="#94a3b8" strokeWidth="1.2" />
                    {/* Conceptual facility and settlement nodes */}
                    <circle cx="84" cy="82" r="5" fill="#14b8a6" />
                    <circle cx="198" cy="98" r="6" fill="#38bdf8" />
                    <circle cx="258" cy="118" r="4.5" fill="#14b8a6" />
                    <circle cx="114" cy="154" r="4.5" fill="#f59e0b" />
                  </svg>
                  <div className="mt-2 flex items-center justify-between text-[11px] text-slate-400">
                    <span className="flex items-center gap-1.5">
                      <MapPin className="h-3 w-3 text-teal-400 dark:text-primary" />
                      PostGIS + MapLibre Architecture
                    </span>
                    <span className="tabular-nums-mono">Illustration Only</span>
                  </div>
                </div>

                <div className="mt-3 grid grid-cols-3 gap-2 text-center">
                  <div className="rounded border border-border bg-card p-2">
                    <div className="text-[11px] font-semibold text-foreground">Village</div>
                    <div className="text-[10px] text-muted-foreground">Condition &amp; Demand</div>
                  </div>
                  <div className="rounded border border-border bg-card p-2">
                    <div className="text-[11px] font-semibold text-foreground">Regional</div>
                    <div className="text-[10px] text-muted-foreground">Access &amp; Gaps</div>
                  </div>
                  <div className="rounded border border-border bg-card p-2">
                    <div className="text-[11px] font-semibold text-foreground">Investment</div>
                    <div className="text-[10px] text-muted-foreground">Sim &amp; Budgets</div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Platform Capabilities */}
        <section id="capabilities" className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
          <div className="max-w-2xl">
            <p className="text-xs font-semibold uppercase tracking-wider text-primary">
              Platform Capabilities
            </p>
            <h2 className="mt-1.5 text-2xl font-semibold tracking-tight">
              Three Interconnected Intelligence Levels
            </h2>
            <p className="mt-2 text-sm text-muted-foreground">
              Every analytical workflow connects local village realities to regional spatial
              disparities and budget-constrained investment decisions.
            </p>
          </div>

          <div className="mt-8 grid gap-5 md:grid-cols-3">
            <Card>
              <CardHeader>
                <div className="mb-2 flex h-9 w-9 items-center justify-center rounded-md bg-blue-50 text-blue-700 dark:bg-muted dark:text-primary">
                  <Building2 className="h-4 w-4" />
                </div>
                <CardTitle>Village Intelligence</CardTitle>
                <CardDescription>
                  Evaluate local public infrastructure beyond binary presence.
                </CardDescription>
              </CardHeader>
              <CardContent className="text-xs leading-relaxed text-muted-foreground">
                Track physical condition, operational status, facility capacity, population demand,
                and explicit source confidence across 10+ extensible infrastructure sectors.
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <div className="mb-2 flex h-9 w-9 items-center justify-center rounded-md bg-primary/10 text-primary">
                  <Compass className="h-4 w-4" />
                </div>
                <CardTitle>Regional Intelligence</CardTitle>
                <CardDescription>
                  Locate underserved populations and spatial bottlenecks across blocks.
                </CardDescription>
              </CardHeader>
              <CardContent className="text-xs leading-relaxed text-muted-foreground">
                Model road-network travel times, seasonal monsoon isolation, catchment coverage, and
                root-cause infrastructure gaps across multi-village clusters.
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <div className="mb-2 flex h-9 w-9 items-center justify-center rounded-md bg-emerald-50 text-emerald-700 dark:bg-muted dark:text-primary">
                  <TrendingUp className="h-4 w-4" />
                </div>
                <CardTitle>Investment &amp; Progress Intelligence</CardTitle>
                <CardDescription>
                  Prioritize interventions and verify post-completion outcomes.
                </CardDescription>
              </CardHeader>
              <CardContent className="text-xs leading-relaxed text-muted-foreground">
                Compare new construction against facility upgrades, inspect impact estimates,
                monitor implementation status, and generate evidence-based development reports.
              </CardContent>
            </Card>
          </div>
        </section>

        {/* How It Works */}
        <section id="workflow" className="border-y border-border bg-card">
          <div className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
            <div className="max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-wider text-primary">
                How It Works
              </p>
              <h2 className="mt-1.5 text-2xl font-semibold tracking-tight">
                End-to-End Rural Planning Workflow
              </h2>
            </div>

            <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {WORKFLOW_STEPS.map((item) => (
                <div
                  key={item.step}
                  className="flex gap-3.5 rounded-lg border border-border bg-background p-4"
                >
                  <span className="tabular-nums-mono flex h-7 w-7 shrink-0 items-center justify-center rounded bg-primary/10 text-xs font-semibold text-primary">
                    {item.step}
                  </span>
                  <div>
                    <h3 className="text-sm font-semibold">{item.title}</h3>
                    <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                      {item.detail}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Khordha Pilot */}
        <section className="border-y border-border bg-muted/30">
          <div className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
            <div className="max-w-3xl">
              <p className="text-xs font-semibold uppercase tracking-wider text-primary">Khordha Pilot</p>
              <h2 className="mt-1.5 text-2xl font-semibold tracking-tight">
                A transparent, source-governed district demonstration
              </h2>
              <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                The public demo uses the existing Khordha pilot records. Population and facility
                observations remain historical or unverified where the source records require it.
              </p>
            </div>
            <div className="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              {[
                ["96", "geographic entities"],
                ["84", "villages"],
                ["83", "imported population observations"],
                ["37,388", "imported population (2011)"],
                ["7,864", "imported households"],
                ["920", "imported road segments"],
                ["31", "unverified OSM facilities"],
                ["60", "DHH facilities staged"],
                ["884", "existing recommendations"],
                ["100%", "recommendations with insufficient cost data"],
              ].map(([value, label]) => (
                <div key={label} className="rounded-lg border border-border bg-card p-4">
                  <div className="text-xl font-semibold tabular-nums-mono text-foreground">{value}</div>
                  <div className="mt-1 text-xs text-muted-foreground">{label}</div>
                </div>
              ))}
            </div>
            <p className="mt-4 text-xs leading-relaxed text-muted-foreground">
              Reconciliation separately records 42,741 people and 8,889 households; this is not
              substituted for the 37,388-person imported database total. The 60 DHH records remain
              staged, suspected gaps remain suspected, and unknown costs remain unknown.
            </p>
          </div>
        </section>

        {/* About / Engineering Integrity */}
        <section id="about" className="mx-auto max-w-6xl px-4 py-14 sm:px-6">
          <div className="grid gap-6 rounded-lg border border-border bg-card p-6 md:grid-cols-3">
            <div className="flex gap-3">
              <Database className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
              <div>
                <h3 className="text-sm font-semibold">Epistemic Provenance</h3>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                  Separates verified records from historical census baselines, estimates, and
                  unverified submissions.
                </p>
              </div>
            </div>
            <div className="flex gap-3">
              <Layers className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
              <div>
                <h3 className="text-sm font-semibold">Spatial Backend Engine</h3>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                  Powered by PostgreSQL + PostGIS and Python + FastAPI so spatial logic stays
                  auditable and centralized.
                </p>
              </div>
            </div>
            <div className="flex gap-3">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
              <div>
                <h3 className="text-sm font-semibold">Multi-District Ready</h3>
                <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                  Architected around a one-district pilot strategy while supporting seamless state
                  and multi-district scaling.
                </p>
              </div>
            </div>
          </div>

          <div className="mt-6 flex flex-col items-start justify-between gap-4 rounded-lg border border-border bg-muted/40 p-5 sm:flex-row sm:items-center">
            <div className="flex items-center gap-3">
              <GitBranch className="h-4 w-4 text-primary" />
              <p className="text-xs text-muted-foreground">
                Currently in <strong className="text-foreground">Phase 10</strong>: public
                read-only demo access, evidence monitoring and development reports are available
                alongside authorized government sign-in.
              </p>
            </div>
            <Button size="sm" asChild>
              <Link to="/login?demo=1">Explore GramLens Demo</Link>
            </Button>
          </div>
        </section>

        {/* Developers / Development Team */}
        <section id="developers" className="border-t border-border bg-card/50">
          <div className="mx-auto max-w-6xl px-4 py-12 sm:px-6">
            <DevelopmentTeamSection />
          </div>
        </section>
      </main>

      <PublicFooter />
    </div>
  );
}
