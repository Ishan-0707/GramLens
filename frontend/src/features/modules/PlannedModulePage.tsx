import { ArrowLeft, LockKeyhole } from "lucide-react";
import { Link, useParams } from "react-router-dom";

import { EmptyState } from "@/components/shared/EmptyState";
import { IntelligenceBadge } from "@/components/shared/IntelligenceBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { SIDEBAR_NAV_ITEMS } from "@/types/navigation";

export function PlannedModulePage() {
  const { slug } = useParams<{ slug: string }>();
  const moduleItem = SIDEBAR_NAV_ITEMS.find((item) => item.path.endsWith(`/${slug ?? ""}`));

  if (!moduleItem) {
    return (
      <EmptyState
        icon={LockKeyhole}
        title="Module Not Found"
        description="The requested GramLens module route does not exist in the Phase 1 workspace directory."
        action={
          <Button size="sm" variant="outline" asChild>
            <Link to="/app">
              <ArrowLeft className="h-3.5 w-3.5" />
              Back to Overview
            </Link>
          </Button>
        }
      />
    );
  }

  return (
    <div className="gl-page space-y-4">
      <Card>
        <CardHeader>
          <div className="flex flex-wrap items-center gap-2">
            <IntelligenceBadge level={moduleItem.intelligenceLevel} />
            <Badge variant="warning">Scheduled for Phase {moduleItem.targetPhase}</Badge>
          </div>
          <CardTitle className="pt-2 text-lg">{moduleItem.label}</CardTitle>
          <CardDescription>{moduleItem.summary}</CardDescription>
        </CardHeader>
        <CardContent>
          <EmptyState
            icon={LockKeyhole}
            title={`Planned Capability — Phase ${moduleItem.targetPhase}`}
            description="This module is part of the approved GramLens roadmap and remains unavailable until that implementation phase is authorized. No placeholder metrics or simulated map layers are shown."
            action={
              <Button size="sm" variant="outline" asChild>
                <Link to="/app">
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Return to Workspace Overview
                </Link>
              </Button>
            }
          />
        </CardContent>
      </Card>
    </div>
  );
}
