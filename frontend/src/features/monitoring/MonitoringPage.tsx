import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Activity, AlertTriangle, CalendarClock, Database, ShieldAlert } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ErrorState } from "@/components/shared/ErrorState";
import { LoadingState } from "@/components/shared/LoadingState";
import { monitoringService } from "@/services/monitoringService";

export function MonitoringPage() {
  const [includeSynthetic, setIncludeSynthetic] = React.useState(false);

  const summaryQuery = useQuery({
    queryKey: ["monitoring-summary", includeSynthetic],
    queryFn: () => monitoringService.summary(includeSynthetic),
  });
  const historyQuery = useQuery({
    queryKey: ["monitoring-assessment-history"],
    queryFn: () => monitoringService.assessmentHistory(25),
  });

  if (summaryQuery.isLoading) return <LoadingState rows={6} />;
  if (summaryQuery.isError) {
    return (
      <ErrorState
        message="Development monitoring data could not be loaded."
        code="MONITORING_UNAVAILABLE"
        onRetry={() => void summaryQuery.refetch()}
      />
    );
  }

  const data = summaryQuery.data!;
  const populationDisplay =
    data.population.imported_population !== null && data.population.imported_population !== undefined
      ? data.population.imported_population.toLocaleString("en-IN")
      : "Unavailable";
  const householdsDisplay =
    data.population.households !== null && data.population.households !== undefined
      ? data.population.households.toLocaleString("en-IN")
      : "Unavailable";
  const refYearsDisplay =
    data.population.reference_year_min !== null && data.population.reference_year_max !== null
      ? `${data.population.reference_year_min}–${data.population.reference_year_max}`
      : "Unavailable";

  return (
    <div className="gl-page space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-wider text-primary">Phase 10</p>
          <h2 className="mt-1 text-xl font-semibold">Development Monitoring</h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Evidence-based status for {data.district}
            {data.lgd_code ? ` (LGD ${data.lgd_code})` : ""}
          </p>
        </div>
        <label className="flex cursor-pointer items-center gap-2 self-start rounded-md border border-border bg-card px-3 py-1.5 text-xs font-medium">
          <input
            type="checkbox"
            checked={includeSynthetic}
            onChange={(event) => setIncludeSynthetic(event.target.checked)}
            className="rounded border-border"
          />
          Include synthetic fixtures
        </label>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[
          [
            "Geographic entities",
            Object.values(data.scope_counts).reduce((sum, value) => sum + value, 0),
          ],
          ["Facilities", data.facilities.total],
          ["Population observations", data.population.observation_count],
          ["Recommendations", data.recommendations.total],
        ].map(([label, value]) => (
          <Card key={String(label)}>
            <CardHeader className="pb-2">
              <CardDescription>{label}</CardDescription>
            </CardHeader>
            <CardContent className="text-2xl font-semibold tabular-nums">{String(value)}</CardContent>
          </Card>
        ))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Database className="h-4 w-4 text-primary" />
              Data Freshness
            </CardTitle>
            <CardDescription>Latest active observations and verification status</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2 text-xs">
            <div className="flex justify-between">
              <span>Imported population</span>
              <strong className="tabular-nums">{populationDisplay}</strong>
            </div>
            <div className="flex justify-between">
              <span>Households</span>
              <strong className="tabular-nums">{householdsDisplay}</strong>
            </div>
            <div className="flex justify-between">
              <span>Reference year</span>
              <strong className="tabular-nums">{refYearsDisplay}</strong>
            </div>
            <div className="flex justify-between">
              <span>Unverified or stale facilities</span>
              <strong className="tabular-nums">{data.facilities.unverified_or_stale}</strong>
            </div>
            <div className="flex justify-between">
              <span>Recommendations missing cost data</span>
              <strong className="tabular-nums">{data.recommendations.insufficient_cost_data}</strong>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-primary" />
              Gap Distribution
            </CardTitle>
            <CardDescription>Epistemic classifications remain distinct</CardDescription>
          </CardHeader>
          <CardContent className="grid gap-2 sm:grid-cols-2">
            {Object.entries(data.gap_status_counts).map(([status, value]) => (
              <div
                key={status}
                className="rounded-md border border-border bg-background px-3 py-2 text-xs"
              >
                <div className="capitalize text-muted-foreground">
                  {status.replaceAll("_", " ")}
                </div>
                <div className="mt-0.5 font-semibold tabular-nums">{value}</div>
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <CalendarClock className="h-4 w-4 text-primary" />
              Historical Tracking
            </CardTitle>
            <CardDescription>Persisted analytical run timestamps</CardDescription>
          </CardHeader>
          <CardContent className="space-y-3 text-xs">
            <div className="space-y-1 text-muted-foreground">
              <div>Latest assessment: {data.historical_tracking.latest_assessment_at ?? "Unavailable"}</div>
              <div>Latest gap run: {data.historical_tracking.latest_gap_run_at ?? "Unavailable"}</div>
            </div>
            {historyQuery.isLoading ? (
              <LoadingState rows={2} />
            ) : historyQuery.isError ? (
              <p className="text-destructive">Assessment history unavailable.</p>
            ) : historyQuery.data?.items.length ? (
              <div className="max-h-48 overflow-y-auto rounded border border-border">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border bg-muted/40 text-muted-foreground">
                    <tr>
                      <th className="px-2 py-1.5 font-medium">Scope</th>
                      <th className="px-2 py-1.5 font-medium">Status</th>
                      <th className="px-2 py-1.5 font-medium">Timestamp</th>
                    </tr>
                  </thead>
                  <tbody>
                    {historyQuery.data.items.map((item) => (
                      <tr key={item.assessment_run_id} className="border-b border-border/60 last:border-0">
                        <td className="px-2 py-1.5 capitalize">{item.scope_level}</td>
                        <td className="px-2 py-1.5">{item.status}</td>
                        <td className="px-2 py-1.5 tabular-nums">{item.assessment_date}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <p className="text-muted-foreground">No assessment history runs recorded in scope.</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <AlertTriangle className="h-4 w-4 text-primary" />
              Data-Supported Alerts
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {data.alerts.length === 0 ? (
              <p className="text-xs text-muted-foreground">No current data-supported alerts.</p>
            ) : (
              data.alerts.map((alert) => (
                <div
                  key={alert.code}
                  className="rounded-md border border-border bg-background p-2.5 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <strong>{alert.code}</strong>
                    <Badge variant={alert.severity === "warning" ? "warning" : "secondary"}>
                      {alert.severity}
                    </Badge>
                  </div>
                  <p className="mt-1 text-muted-foreground">{alert.message}</p>
                </div>
              ))
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Implementation Status</CardTitle>
          <CardDescription>{data.implementation_status.reason}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          <Badge variant="outline" className="capitalize">
            {data.implementation_status.status.replaceAll("_", " ")}
          </Badge>
          {data.limitations?.length ? (
            <div className="rounded-md border border-border bg-muted/30 p-3 text-xs text-muted-foreground">
              <p className="mb-1 flex items-center gap-1.5 font-medium text-foreground">
                <ShieldAlert className="h-3.5 w-3.5 text-primary" />
                Evidence &amp; Limitations
              </p>
              <ul className="list-disc space-y-1 pl-4">
                {data.limitations.map((limitation) => (
                  <li key={limitation}>{limitation}</li>
                ))}
              </ul>
            </div>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
