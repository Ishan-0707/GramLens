import { Layers } from "lucide-react";

import { DevelopmentTeamSection } from "@/components/shared/DevelopmentTeamSection";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export function DevelopersPage() {
  return (
    <div className="gl-page space-y-6">
      <DevelopmentTeamSection />

      <Card>
        <CardHeader>
          <div className="flex items-center gap-2">
            <Layers className="h-4 w-4 text-primary" />
            <CardTitle className="text-base">Project Information</CardTitle>
          </div>
          <CardDescription>
            GramLens — Rural Development Intelligence &amp; Planning Platform
          </CardDescription>
        </CardHeader>
        <CardContent className="text-xs leading-relaxed text-muted-foreground">
          Built as a transparent, PostGIS-backed planning workbench connecting administrative
          geography, public-service infrastructure, facility condition &amp; capacity assessments,
          road-network accessibility, and infrastructure gap intelligence.
        </CardContent>
      </Card>
    </div>
  );
}
