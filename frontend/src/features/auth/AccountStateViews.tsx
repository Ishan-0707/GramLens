import { ShieldAlert, UserX } from "lucide-react";
import { Link } from "react-router-dom";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

export function AccessDeniedView({
  title = "Access Denied",
  message = "Your current role does not have permission to access this workspace section.",
}: {
  title?: string;
  message?: string;
}) {
  return (
    <Card className="mx-auto max-w-lg border-red-200 dark:border-red-900/60">
      <CardHeader>
        <div className="mb-2 flex h-10 w-10 items-center justify-center rounded-md bg-red-50 text-red-600 dark:bg-red-950/60 dark:text-red-400">
          <ShieldAlert className="h-5 w-5" />
        </div>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{message}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-wrap gap-2">
        <Button size="sm" variant="outline" asChild>
          <Link to="/app">Return to Workspace Overview</Link>
        </Button>
      </CardContent>
    </Card>
  );
}

export function AccountBlockedView({
  message,
  onSignOut,
}: {
  message: string;
  onSignOut: () => void;
}) {
  return (
    <div className="gl-page gl-grid flex min-h-screen items-center justify-center bg-background px-4">
      <Card className="w-full max-w-md border-red-200 dark:border-red-900/60">
        <CardHeader>
          <div className="mb-2 flex h-10 w-10 items-center justify-center rounded-md bg-red-50 text-red-600 dark:bg-red-950/60 dark:text-red-400">
            <UserX className="h-5 w-5" />
          </div>
          <CardTitle>Account Access Restricted</CardTitle>
          <CardDescription>{message}</CardDescription>
        </CardHeader>
        <CardContent className="flex gap-2">
          <Button size="sm" variant="destructive" onClick={onSignOut}>
            Sign Out
          </Button>
          <Button size="sm" variant="outline" asChild>
            <Link to="/">Return Home</Link>
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
