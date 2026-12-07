import { useQueryClient } from "@tanstack/react-query";
import type { Session } from "@supabase/supabase-js";
import * as React from "react";

import {
  AuthContext,
  type AuthActionResult,
  type AuthContextValue,
  type MfaEnrollmentState,
} from "@/contexts/auth-context";
import {
  isSupabaseConfigured,
  SUPABASE_CONFIG_ERROR,
  supabaseClient,
} from "@/lib/supabase";
import { ApiClientError, registerAuthClientHooks } from "@/services/apiClient";
import { authService } from "@/services/authService";
import type { AuthenticatedUser } from "@/types/api";

export type { AuthActionResult, AuthContextValue, MfaEnrollmentState };

export interface AuthProviderProps {
  children: React.ReactNode;
  /** Optional dependency injection strictly for unit/component tests */
  testOverrides?: Partial<AuthContextValue>;
}

interface ProfileLoadResult {
  ok: boolean;
  mfaRequired?: boolean;
  verifiedFactorId?: string | null;
  error?: string;
}

function formatSupabaseErrorMessage(message: string | undefined, fallback: string): string {
  const normalized = (message ?? "").trim();
  if (!normalized) return fallback;
  if (/failed to fetch|networkerror|fetch failed/i.test(normalized)) {
    return "Unable to reach the authentication server. Verify the backend API and Supabase settings are running.";
  }
  return normalized;
}

export function AuthProvider({ children, testOverrides }: AuthProviderProps) {
  const queryClient = useQueryClient();
  const [accessToken, setAccessToken] = React.useState<string | null>(null);
  const [user, setUser] = React.useState<AuthenticatedUser | null>(null);
  const [isLoading, setIsLoading] = React.useState<boolean>(() =>
    testOverrides ? false : isSupabaseConfigured
  );
  const [sessionExpired, setSessionExpired] = React.useState(false);
  const [accountBlockedMessage, setAccountBlockedMessage] = React.useState<string | null>(null);
  const [authError, setAuthError] = React.useState<string | null>(null);
  const [mfaRequired, setMfaRequired] = React.useState(false);
  const [mfaVerifiedFactorId, setMfaVerifiedFactorId] = React.useState<string | null>(null);
  const [mfaEnrollment, setMfaEnrollment] = React.useState<MfaEnrollmentState | null>(null);

  const lastLoadedTokenRef = React.useRef<string | null>(null);
  const tokenRef = React.useRef<string | null>(null);
  tokenRef.current = accessToken;

  const inspectMfaFactors = React.useCallback(async (): Promise<string | null> => {
    if (!supabaseClient) return null;
    try {
      const { data } = await supabaseClient.auth.mfa.listFactors();
      const verified = data?.totp?.find((f) => f.status === "verified");
      return verified?.id ?? null;
    } catch {
      return null;
    }
  }, []);

  const loadBackendProfile = React.useCallback(
    async (token: string, force = false): Promise<ProfileLoadResult> => {
      if (!force && lastLoadedTokenRef.current === token) {
        return { ok: true };
      }
      lastLoadedTokenRef.current = token;
      setIsLoading(true);
      setAccountBlockedMessage(null);
      setAuthError(null);
      try {
        const profile = await authService.getMe(token);
        setUser(profile);
        setSessionExpired(false);
        setMfaRequired(false);
        setMfaVerifiedFactorId(null);
        setMfaEnrollment(null);
        return { ok: true };
      } catch (err) {
        lastLoadedTokenRef.current = null;
        setUser(null);
        if (err instanceof ApiClientError) {
          if (err.code === "PLATFORM_OWNER_MFA_REQUIRED") {
            const verifiedFactorId = await inspectMfaFactors();
            setMfaRequired(true);
            setMfaVerifiedFactorId(verifiedFactorId);
            return {
              ok: false,
              mfaRequired: true,
              verifiedFactorId,
              error: err.message,
            };
          }
          if (err.code === "ACCOUNT_INACTIVE") {
            setAccountBlockedMessage(err.message);
            return { ok: false, error: err.message };
          }
          if (err.status === 401) {
            setSessionExpired(true);
            const message = "Your session has expired or is invalid. Please sign in again.";
            setAuthError(message);
            if (supabaseClient) {
              await supabaseClient.auth.signOut();
            }
            setAccessToken(null);
            return { ok: false, error: message };
          }
          setAuthError(err.message);
          return { ok: false, error: err.message };
        }
        const fallbackMsg = "Failed to synchronize user profile with GramLens backend.";
        setAuthError(fallbackMsg);
        return { ok: false, error: fallbackMsg };
      } finally {
        setIsLoading(false);
      }
    },
    [inspectMfaFactors]
  );

  const handleUnauthorized = React.useCallback(() => {
    setSessionExpired(true);
    setUser(null);
    setAccessToken(null);
    setMfaRequired(false);
    setMfaVerifiedFactorId(null);
    setMfaEnrollment(null);
    lastLoadedTokenRef.current = null;
    queryClient.clear();
  }, [queryClient]);

  React.useEffect(() => {
    if (testOverrides) {
      return;
    }
    registerAuthClientHooks(() => tokenRef.current, handleUnauthorized);
    return () => registerAuthClientHooks(null, null);
  }, [handleUnauthorized, testOverrides]);

  React.useEffect(() => {
    if (testOverrides || !supabaseClient) {
      setIsLoading(false);
      return;
    }

    let mounted = true;

    const applySession = async (session: Session | null) => {
      if (!mounted) return;
      const nextToken = session?.access_token ?? null;
      setAccessToken(nextToken);
      if (nextToken) {
        await loadBackendProfile(nextToken);
      } else {
        lastLoadedTokenRef.current = null;
        setUser(null);
        setMfaRequired(false);
        setMfaVerifiedFactorId(null);
        setMfaEnrollment(null);
        setIsLoading(false);
      }
    };

    supabaseClient.auth
      .getSession()
      .then(({ data, error }) => {
        if (!mounted) return;
        if (error) {
          setAuthError(formatSupabaseErrorMessage(error.message, "Unable to restore session."));
          setIsLoading(false);
          return;
        }
        void applySession(data.session);
      })
      .catch(() => {
        if (mounted) {
          setAuthError("Unable to restore authentication session.");
          setIsLoading(false);
        }
      });

    const {
      data: { subscription },
    } = supabaseClient.auth.onAuthStateChange((event, session) => {
      if (!mounted) return;
      if (event === "SIGNED_OUT") {
        lastLoadedTokenRef.current = null;
        setAccessToken(null);
        setUser(null);
        setAccountBlockedMessage(null);
        setMfaRequired(false);
        setMfaVerifiedFactorId(null);
        setMfaEnrollment(null);
        queryClient.clear();
        setIsLoading(false);
        return;
      }
      if (
        event === "TOKEN_REFRESHED" ||
        event === "SIGNED_IN" ||
        event === "MFA_CHALLENGE_VERIFIED"
      ) {
        setSessionExpired(false);
        void applySession(session);
      }
    });

    return () => {
      mounted = false;
      subscription.unsubscribe();
    };
  }, [loadBackendProfile, queryClient, testOverrides]);

  const startMfaEnrollment = React.useCallback(
    async (friendlyName = "GramLens Authenticator"): Promise<AuthActionResult> => {
      if (!supabaseClient) {
        return { error: SUPABASE_CONFIG_ERROR };
      }
      try {
        const { data, error } = await supabaseClient.auth.mfa.enroll({
          factorType: "totp",
          friendlyName,
        });
        if (error || !data) {
          return {
            error: formatSupabaseErrorMessage(
              error?.message,
              "Unable to initiate TOTP authenticator enrollment."
            ),
          };
        }
        setMfaEnrollment({
          factorId: data.id,
          secret: data.totp.secret,
          uri: data.totp.uri,
          qrCode: data.totp.qr_code || undefined,
          friendlyName: data.friendly_name ?? friendlyName,
        });
        return {};
      } catch (err) {
        return {
          error:
            err instanceof Error
              ? formatSupabaseErrorMessage(err.message, "MFA enrollment failed.")
              : "MFA enrollment failed.",
        };
      }
    },
    []
  );

  const verifyMfaCode = React.useCallback(
    async (code: string, factorIdOverride?: string): Promise<AuthActionResult> => {
      if (!supabaseClient) {
        return { error: SUPABASE_CONFIG_ERROR };
      }
      const targetFactorId = factorIdOverride ?? mfaEnrollment?.factorId ?? mfaVerifiedFactorId;
      if (!targetFactorId) {
        return { error: "No MFA factor is available for verification. Enroll an authenticator first." };
      }
      setAuthError(null);
      try {
        const { data, error } = await supabaseClient.auth.mfa.challengeAndVerify({
          factorId: targetFactorId,
          code: code.trim(),
        });
        if (error) {
          return {
            error: formatSupabaseErrorMessage(error.message, "Invalid 6-digit verification code."),
          };
        }
        let nextToken =
          (data as { access_token?: string } | null)?.access_token ?? null;
        if (!nextToken) {
          const { data: sessionRes } = await supabaseClient.auth.getSession();
          nextToken = sessionRes.session?.access_token ?? null;
        }
        if (!nextToken) {
          return { error: "MFA verified, but no updated session token was returned." };
        }
        setAccessToken(nextToken);
        const profileResult = await loadBackendProfile(nextToken, true);
        if (!profileResult.ok) {
          return { error: profileResult.error || "Unable to verify elevated session with backend." };
        }
        return {};
      } catch (err) {
        return {
          error:
            err instanceof Error
              ? formatSupabaseErrorMessage(err.message, "MFA verification failed.")
              : "MFA verification failed.",
        };
      }
    },
    [loadBackendProfile, mfaEnrollment?.factorId, mfaVerifiedFactorId]
  );

  const signOut = React.useCallback(async () => {
    lastLoadedTokenRef.current = null;
    setAccessToken(null);
    setUser(null);
    setAccountBlockedMessage(null);
    setAuthError(null);
    setSessionExpired(false);
    setMfaRequired(false);
    setMfaVerifiedFactorId(null);
    setMfaEnrollment(null);
    queryClient.clear();
    if (supabaseClient) {
      try {
        await supabaseClient.auth.signOut();
      } catch {
        // Local session state is already cleared cleanly.
      }
    }
  }, [queryClient]);

  const cancelMfa = React.useCallback(async () => {
    await signOut();
  }, [signOut]);

  const signIn = React.useCallback(
    async (email: string, password: string): Promise<AuthActionResult> => {
      if (!supabaseClient) {
        return { error: SUPABASE_CONFIG_ERROR };
      }
      setAuthError(null);
      setSessionExpired(false);
      setAccountBlockedMessage(null);
      setMfaRequired(false);
      setMfaVerifiedFactorId(null);
      setMfaEnrollment(null);

      try {
        const { data, error } = await supabaseClient.auth.signInWithPassword({ email, password });
        if (error) {
          return {
            error: formatSupabaseErrorMessage(error.message, "Invalid login credentials."),
          };
        }
        if (!data.session?.access_token) {
          return { error: "Authentication succeeded without returning an access token." };
        }
        setAccessToken(data.session.access_token);
        const profileResult = await loadBackendProfile(data.session.access_token, true);
        if (!profileResult.ok) {
          if (profileResult.mfaRequired) {
            if (!profileResult.verifiedFactorId) {
              const enrollRes = await startMfaEnrollment();
              if (enrollRes.error) {
                return { mfaRequired: true, error: enrollRes.error };
              }
            }
            return { mfaRequired: true };
          }
          // Non-MFA profile failure (e.g. backend offline, 503, inactive): clean local token unless inactive view applies
          if (!accountBlockedMessage) {
            try {
              await supabaseClient.auth.signOut();
            } catch {
              // Ignore secondary signOut failure when backend is offline.
            }
            setAccessToken(null);
          }
          return { error: profileResult.error || "Sign-in could not be completed." };
        }
        return {};
      } catch (err) {
        return {
          error:
            err instanceof Error
              ? formatSupabaseErrorMessage(
                  err.message,
                  "Unable to reach authentication server."
                )
              : "Unable to reach authentication server.",
        };
      }
    },
    [accountBlockedMessage, loadBackendProfile, startMfaEnrollment]
  );

  const signUp = React.useCallback(
    async (email: string, password: string, fullName: string): Promise<AuthActionResult> => {
      if (!supabaseClient) {
        return { error: SUPABASE_CONFIG_ERROR };
      }
      setAuthError(null);
      const { data, error } = await supabaseClient.auth.signUp({
        email,
        password,
        options: {
          data: { full_name: fullName.trim() },
        },
      });
      if (error) {
        return { error: formatSupabaseErrorMessage(error.message, "Registration failed.") };
      }
      if (data.session?.access_token) {
        setAccessToken(data.session.access_token);
        const res = await loadBackendProfile(data.session.access_token, true);
        if (!res.ok) {
          return { error: res.error || "Failed to load user profile." };
        }
        return { needsEmailConfirmation: false };
      }
      return { needsEmailConfirmation: true };
    },
    [loadBackendProfile]
  );

  const requestPasswordReset = React.useCallback(
    async (email: string): Promise<AuthActionResult> => {
      if (!supabaseClient) {
        return { error: SUPABASE_CONFIG_ERROR };
      }
      const redirectTo = `${window.location.origin}/reset-password`;
      const { error } = await supabaseClient.auth.resetPasswordForEmail(email, { redirectTo });
      if (error) {
        return { error: formatSupabaseErrorMessage(error.message, "Password reset failed.") };
      }
      return {};
    },
    []
  );

  const completePasswordReset = React.useCallback(
    async (newPassword: string): Promise<AuthActionResult> => {
      if (!supabaseClient) {
        return { error: SUPABASE_CONFIG_ERROR };
      }
      const { error } = await supabaseClient.auth.updateUser({ password: newPassword });
      if (error) {
        return { error: formatSupabaseErrorMessage(error.message, "Password update failed.") };
      }
      return {};
    },
    []
  );

  const refreshProfile = React.useCallback(async () => {
    if (tokenRef.current) {
      await loadBackendProfile(tokenRef.current, true);
    }
  }, [loadBackendProfile]);

  const hasPermission = React.useCallback(
    (permission: string) =>
      Boolean(
        user?.roles.some((role) => role.name === "super_admin") ||
          user?.permissions.includes(permission)
      ),
    [user]
  );

  const hasAnyRole = React.useCallback(
    (roles: string[]) => Boolean(user?.roles.some((r) => roles.includes(r.name))),
    [user]
  );

  const clearAuthNotices = React.useCallback(() => {
    setAuthError(null);
    setSessionExpired(false);
    setAccountBlockedMessage(null);
  }, []);

  const defaultValue: AuthContextValue = {
    user,
    accessToken,
    isAuthenticated: Boolean(user && accessToken && user.account_status === "active"),
    isLoading,
    isSupabaseConfigured,
    sessionExpired,
    accountBlockedMessage,
    authError,
    mfaRequired,
    mfaVerifiedFactorId,
    mfaEnrollment,
    signIn,
    signUp,
    startMfaEnrollment,
    verifyMfaCode,
    cancelMfa,
    requestPasswordReset,
    completePasswordReset,
    signOut,
    refreshProfile,
    hasPermission,
    hasAnyRole,
    clearAuthNotices,
  };

  const value: AuthContextValue = testOverrides ? { ...defaultValue, ...testOverrides } : defaultValue;

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
