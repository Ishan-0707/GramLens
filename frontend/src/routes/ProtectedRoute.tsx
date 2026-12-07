import { Navigate, Outlet, useLocation } from "react-router-dom";

import { LoadingState } from "@/components/shared/LoadingState";
import { useAuth } from "@/contexts/auth-context";
import { AccessDeniedView, AccountBlockedView } from "@/features/auth/AccountStateViews";

export interface ProtectedRouteProps {
  requiredPermissions?: string[];
  requiredRoles?: string[];
  children?: React.ReactNode;
}

export function ProtectedRoute({
  requiredPermissions,
  requiredRoles,
  children,
}: ProtectedRouteProps) {
  const location = useLocation();
  const {
    user,
    accessToken,
    isLoading,
    accountBlockedMessage,
    signOut,
    hasPermission,
    hasAnyRole,
  } = useAuth();

  if (isLoading) {
    return (
      <div className="mx-auto max-w-3xl p-8">
        <LoadingState rows={4} />
      </div>
    );
  }

  if (accountBlockedMessage) {
    return <AccountBlockedView message={accountBlockedMessage} onSignOut={() => void signOut()} />;
  }

  if (!accessToken || !user) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  }

  if (user.account_status !== "active") {
    return (
      <AccountBlockedView
        message={`Your account is currently ${user.account_status}. Contact an administrator to restore access.`}
        onSignOut={() => void signOut()}
      />
    );
  }

  if (requiredRoles && requiredRoles.length > 0 && !hasAnyRole(requiredRoles)) {
    return <AccessDeniedView />;
  }

  if (requiredPermissions && requiredPermissions.some((perm) => !hasPermission(perm))) {
    return <AccessDeniedView />;
  }

  return children ? <>{children}</> : <Outlet />;
}
