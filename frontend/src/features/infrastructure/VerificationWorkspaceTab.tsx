import { AlertTriangle, CheckCircle2, Eye, ShieldCheck } from "lucide-react";
import * as React from "react";
import { useQuery } from "@tanstack/react-query";

import { EmptyState } from "@/components/shared/EmptyState";
import { LoadingState } from "@/components/shared/LoadingState";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useAuth } from "@/contexts/auth-context";
import { infraService } from "@/services/infraService";
import type { FacilitySummaryItem } from "@/types/api";

export interface VerificationWorkspaceTabProps {
  includeSynthetic: boolean;
  onSelectFacility: (facilityId: string) => void;
}

export function VerificationWorkspaceTab({
  includeSynthetic,
  onSelectFacility,
}: VerificationWorkspaceTabProps) {
  const { hasPermission } = useAuth();
  const canVerify = hasPermission("infra:verify");

  const pendingQuery = useQuery({
    queryKey: ["infra", "pending-verification", includeSynthetic],
    queryFn: () =>
      infraService.listFacilities({
        verificationStatus: "pending_verification",
        includeSynthetic,
        pageSize: 50,
      }),
  });

  const allNeedsReviewQuery = useQuery({
    queryKey: ["infra", "recent-conflicts", includeSynthetic],
    queryFn: () => infraService.listFacilities({ includeSynthetic, pageSize: 50 }),
  });

  const items = React.useMemo(() => {
    const map = new Map<string, FacilitySummaryItem>();
    for (const item of pendingQuery.data?.items ?? []) {
      map.set(item.id, item);
    }
    for (const item of allNeedsReviewQuery.data?.items ?? []) {
      if (item.has_conflicting_sources || item.verification_status === "unverified") {
        map.set(item.id, item);
      }
    }
    return Array.from(map.values());
  }, [pendingQuery.data, allNeedsReviewQuery.data]);

  if (pendingQuery.isLoading) {
    return <LoadingState rows={4} />;
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-sm font-semibold">
          <ShieldCheck className="h-4 w-4 text-primary" />
          Verification &amp; Source-Conflict Queue ({items.length})
        </CardTitle>
        <CardDescription className="text-xs">
          Review pending submissions, inspect multi-source disagreements, and record official
          maker-checker verification sign-off.
        </CardDescription>
      </CardHeader>
      <CardContent>
        {!canVerify ? (
          <div className="mb-3 rounded border border-amber-200 bg-amber-50 p-2.5 text-xs text-amber-900">
            Read-only view: verification sign-off requires Block Planner, District Planner, or
            State Admin authorization.
          </div>
        ) : null}

        {items.length === 0 ? (
          <EmptyState
            icon={CheckCircle2}
            title="No Facilities Pending Verification"
            description="All currently recorded facilities are verified or resolved without source conflicts."
          />
        ) : (
          <div className="space-y-2">
            {items.map((item) => (
              <div
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border p-3 text-xs"
              >
                <div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-semibold text-foreground">{item.facility_name}</span>
                    <Badge variant="outline">{item.category_name}</Badge>
                    <Badge variant={item.has_conflicting_sources ? "destructive" : "warning"}>
                      {item.has_conflicting_sources ? (
                        <>
                          <AlertTriangle className="mr-1 h-3 w-3" /> Conflict Detected
                        </>
                      ) : (
                        item.verification_status
                      )}
                    </Badge>
                  </div>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    {item.geographic_entity.official_name} ({item.geographic_entity.admin_level}) ·
                    Status: {item.operational_status} · Condition: {item.physical_condition}
                  </p>
                </div>

                <Button
                  type="button"
                  size="sm"
                  variant={canVerify ? "default" : "outline"}
                  onClick={() => onSelectFacility(item.id)}
                >
                  <Eye className="h-3.5 w-3.5" />
                  {canVerify ? "Review & Verify" : "Inspect"}
                </Button>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
