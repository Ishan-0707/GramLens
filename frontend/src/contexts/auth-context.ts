import * as React from "react";

import type { AuthenticatedUser } from "@/types/api";

export interface MfaEnrollmentState {
  factorId: string;
  secret: string;
  uri: string;
  qrCode?: string;
  friendlyName?: string;
}

export interface AuthActionResult {
  error?: string;
  needsEmailConfirmation?: boolean;
  mfaRequired?: boolean;
}

export interface AuthContextValue {
  user: AuthenticatedUser | null;
  accessToken: string | null;
  isAuthenticated: boolean;
  isLoading: boolean;
  isSupabaseConfigured: boolean;
  sessionExpired: boolean;
  accountBlockedMessage: string | null;
  authError: string | null;
  mfaRequired: boolean;
  mfaVerifiedFactorId: string | null;
  mfaEnrollment: MfaEnrollmentState | null;
  signIn: (email: string, password: string) => Promise<AuthActionResult>;
  signUp: (email: string, password: string, fullName: string) => Promise<AuthActionResult>;
  startMfaEnrollment: (friendlyName?: string) => Promise<AuthActionResult>;
  verifyMfaCode: (code: string, factorIdOverride?: string) => Promise<AuthActionResult>;
  cancelMfa: () => Promise<void>;
  requestPasswordReset: (email: string) => Promise<AuthActionResult>;
  completePasswordReset: (newPassword: string) => Promise<AuthActionResult>;
  signOut: () => Promise<void>;
  refreshProfile: () => Promise<void>;
  hasPermission: (permission: string) => boolean;
  hasAnyRole: (roles: string[]) => boolean;
  clearAuthNotices: () => void;
}

export const AuthContext = React.createContext<AuthContextValue | null>(null);

export function useAuth(): AuthContextValue {
  const ctx = React.useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside an AuthProvider");
  }
  return ctx;
}
