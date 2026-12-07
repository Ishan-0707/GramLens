import { useQuery } from "@tanstack/react-query";
import { ScrollText } from "lucide-react";
import * as React from "react";

import { EmptyState } from "@/components/shared/EmptyState";
import { ErrorState } from "@/components/shared/ErrorState";
import { LoadingState } from "@/components/shared/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { formatUtcTimestamp } from "@/lib/utils";
import { adminService } from "@/services/adminService";
import { ApiClientError } from "@/services/apiClient";

export function AuditLogsPage() {
  const [page, setPage] = React.useState(1);

  const logsQuery = useQuery({
    queryKey: ["admin", "audit-logs", page],
    queryFn: () => adminService.listAuditLogs(page, 25),
  });

  return (
    <div className="gl-page space-y-5">
    <Card>
      <CardHeader>
        <CardTitle className="text-lg">Security &amp; Administrative Audit Logs</CardTitle>
        <CardDescription>
          Immutable record of user provisioning, profile changes, role assignments, and denied
          authorization attempts.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {logsQuery.isLoading ? (
          <LoadingState rows={5} />
        ) : logsQuery.isError ? (
          <ErrorState
            title="Failed to load audit logs"
            message={
              logsQuery.error instanceof ApiClientError
                ? logsQuery.error.message
                : "Unable to query audit log entries."
            }
            onRetry={() => void logsQuery.refetch()}
          />
        ) : !logsQuery.data || logsQuery.data.items.length === 0 ? (
          <EmptyState
            icon={ScrollText}
            title="No audit events recorded"
            description="Administrative and authentication events will appear here automatically."
          />
        ) : (
          <>
            <div className="overflow-x-auto rounded-md border border-border">
              <table className="w-full border-collapse text-left text-xs">
                <thead className="border-b border-border bg-muted/50 text-[11px] uppercase tracking-wider text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2.5 font-medium">Timestamp</th>
                    <th className="px-3 py-2.5 font-medium">Action</th>
                    <th className="px-3 py-2.5 font-medium">Actor</th>
                    <th className="px-3 py-2.5 font-medium">Resource</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border bg-card">
                  {logsQuery.data.items.map((entry) => (
                    <tr key={entry.id}>
                      <td className="tabular-nums-mono whitespace-nowrap px-3 py-2 text-[11px] text-muted-foreground">
                        {formatUtcTimestamp(entry.created_at)}
                      </td>
                      <td className="px-3 py-2">
                        <Badge variant="outline" className="tabular-nums-mono">
                          {entry.action}
                        </Badge>
                      </td>
                      <td className="px-3 py-2 text-foreground">{entry.actor_email || "System"}</td>
                      <td className="tabular-nums-mono px-3 py-2 text-[11px] text-muted-foreground">
                        {entry.resource_type}
                        {entry.resource_id ? `:${entry.resource_id.slice(0, 8)}` : ""}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span>
                Page {logsQuery.data.page} &bull; {logsQuery.data.total} total events
              </span>
              <div className="flex gap-2">
                <Button
                  size="sm"
                  variant="outline"
                  disabled={page <= 1}
                  onClick={() => setPage((p) => Math.max(1, p - 1))}
                >
                  Previous
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!logsQuery.data.has_next}
                  onClick={() => setPage((p) => p + 1)}
                >
                  Next
                </Button>
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
    </div>
  );
}
