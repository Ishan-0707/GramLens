import { ArrowLeft, KeyRound, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";

import { BrandMark } from "@/components/layout/BrandMark";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export function AuthPreviewPage() {
  return (
    <div className="gl-page gl-grid flex min-h-screen flex-col justify-center bg-background px-4 py-12">
      <div className="mx-auto w-full max-w-lg space-y-5">
        <div className="flex items-center justify-between">
          <Link to="/">
            <BrandMark />
          </Link>
          <Badge variant="success">Authentication Active</Badge>
        </div>

        <Card>
          <CardHeader>
            <div className="mb-2 flex h-9 w-9 items-center justify-center rounded-md bg-primary/10 text-primary">
              <KeyRound className="h-4 w-4" />
            </div>
            <CardTitle className="text-lg">Authentication &amp; Workspace Sign-In</CardTitle>
            <CardDescription>
              GramLens uses Supabase Auth or local development OIDC for identity, with independent
              FastAPI JWT verification and PostgreSQL RBAC authorization.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-xs leading-relaxed text-muted-foreground">
            <div className="rounded-md border border-border bg-muted/40 p-3.5">
              <div className="flex items-center gap-2 font-semibold text-foreground">
                <ShieldCheck className="h-4 w-4 text-primary" />
                Authentication Boundary
              </div>
              <ul className="mt-2 list-disc space-y-1 pl-4">
                <li>No fake login forms or simulated authenticated users are used.</li>
                <li>
                  React manages the user session while FastAPI independently verifies JWKS JWTs
                  and enforces RBAC from PostgreSQL.
                </li>
                <li>Frontend role state will never substitute for backend authorization.</li>
              </ul>
            </div>

            <div className="flex flex-wrap gap-2 pt-1">
              <Button asChild size="sm">
                <Link to="/app">Continue to Foundation Shell</Link>
              </Button>
              <Button asChild size="sm" variant="outline">
                <Link to="/">
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Back to Landing Page
                </Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
