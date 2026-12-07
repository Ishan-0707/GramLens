import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, ArrowLeft, EyeOff, KeyRound, Loader2, ShieldCheck } from "lucide-react";
import * as React from "react";
import { useForm } from "react-hook-form";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import { z } from "zod";

import { BrandMark } from "@/components/layout/BrandMark";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/auth-context";
import { SUPABASE_CONFIG_ERROR } from "@/lib/supabase";

const loginSchema = z.object({
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(6, "Password must be at least 6 characters"),
});

type LoginFormValues = z.infer<typeof loginSchema>;

const demoEmail = ((import.meta.env.VITE_DEMO_EMAIL as string | undefined) ?? "").trim();
const demoPassword = ((import.meta.env.VITE_DEMO_PASSWORD as string | undefined) ?? "").trim();
const demoConfigured = Boolean(demoEmail && demoPassword);

export function LoginPage({ initialMode = "login" }: { initialMode?: "login" | "register" }) {
  void initialMode;
  const [submitError, setSubmitError] = React.useState<string | null>(null);
  const [mfaCode, setMfaCode] = React.useState("");
  const [mfaSubmitting, setMfaSubmitting] = React.useState(false);
  const [demoSubmitting, setDemoSubmitting] = React.useState(false);
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTarget = (location.state as { from?: string } | null)?.from || "/app";
  const {
    isAuthenticated,
    isSupabaseConfigured,
    sessionExpired,
    authError,
    mfaRequired,
    mfaVerifiedFactorId,
    mfaEnrollment,
    signIn,
    startMfaEnrollment,
    verifyMfaCode,
    cancelMfa,
  } = useAuth();

  const loginForm = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: {
      email: "",
      password: "",
    },
  });

  if (isAuthenticated) {
    return <Navigate to={redirectTarget} replace />;
  }

  const handleLogin = async (values: LoginFormValues) => {
    setSubmitError(null);
    const result = await signIn(values.email, values.password);
    if (result.mfaRequired) {
      if (result.error) {
        setSubmitError(result.error);
      }
      return;
    }
    if (result.error) {
      setSubmitError(result.error);
      return;
    }
    navigate(redirectTarget, { replace: true });
  };

  const handleDemoLogin = async () => {
    if (!demoConfigured) {
      setSubmitError("Demo credentials are not configured for this environment.");
      return;
    }
    setDemoSubmitting(true);
    setSubmitError(null);
    try {
      const result = await signIn(demoEmail, demoPassword);
      if (result.error) {
        setSubmitError(result.error);
        return;
      }
      if (!result.mfaRequired) {
        navigate(redirectTarget, { replace: true });
      }
    } finally {
      setDemoSubmitting(false);
    }
  };

  const handleVerifyMfa = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleaned = mfaCode.replace(/\s+/g, "");
    if (!/^\d{6}$/.test(cleaned)) {
      setSubmitError("Enter the 6-digit verification code from your authenticator app.");
      return;
    }
    setMfaSubmitting(true);
    setSubmitError(null);
    try {
      const result = await verifyMfaCode(cleaned);
      if (result.error) {
        setSubmitError(result.error);
        return;
      }
      setMfaCode("");
      navigate(redirectTarget, { replace: true });
    } finally {
      setMfaSubmitting(false);
    }
  };

  const handleStartMfaSetup = async () => {
    setSubmitError(null);
    const result = await startMfaEnrollment();
    if (result.error) {
      setSubmitError(result.error);
    }
  };

  return (
    <div className="gl-page gl-grid flex min-h-screen flex-col justify-center bg-background px-4 py-10">
      <div className="mx-auto grid w-full max-w-4xl gap-8 lg:grid-cols-12 lg:items-center">
        <div className="space-y-4 lg:col-span-5">
          <Link to="/" aria-label="GramLens Home"><BrandMark /></Link>
          <h1 className="text-2xl font-semibold tracking-tight text-foreground">
            Rural Development Intelligence Workspace
          </h1>
          <p className="text-xs leading-relaxed text-muted-foreground">
            Sign in with authorized Supabase credentials or explore the restricted Khordha pilot
            demo. GramLens verifies every session independently and enforces permissions server-side.
          </p>
          <div className="flex flex-wrap gap-2">
            <Badge variant="secondary">Supabase Auth</Badge>
            <Badge variant="secondary">JWKS Verified</Badge>
            <Badge variant="secondary">Server-Side RBAC</Badge>
          </div>
        </div>

        <Card className="lg:col-span-7">
          <CardHeader>
            <div className="flex items-center gap-2">
              {mfaRequired ? (
                <ShieldCheck className="h-4 w-4 text-primary" />
              ) : (
                <KeyRound className="h-4 w-4 text-primary" />
              )}
              <CardTitle className="text-base">
                {mfaRequired ? "Platform Owner MFA Verification" : "Sign in to GramLens"}
              </CardTitle>
            </div>
            <CardDescription>
              {mfaRequired
                ? "Platform Owner access enforces two-factor authentication (aal2)."
                : "Authorized government access or public read-only demonstration."}
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-4">
            {!isSupabaseConfigured ? (
              <div role="alert" className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900 dark:border-amber-900 dark:bg-amber-950/60 dark:text-amber-200">
                <AlertCircle className="mr-2 inline h-4 w-4" />
                {SUPABASE_CONFIG_ERROR}
              </div>
            ) : null}

            {sessionExpired ? (
              <div role="alert" className="rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
                Your previous session expired. Sign in again.
              </div>
            ) : null}

            {submitError || authError ? (
              <div role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-900 dark:border-red-900 dark:bg-red-950/60 dark:text-red-200">
                {submitError || authError}
              </div>
            ) : null}

            {mfaRequired ? (
              <div className="space-y-4">
                {mfaEnrollment ? (
                  <div className="space-y-2.5 rounded-lg border border-border bg-muted/40 p-3.5 text-xs">
                    <div className="font-semibold text-foreground">
                      Enroll TOTP Authenticator App
                    </div>
                    <p className="text-[11px] leading-relaxed text-muted-foreground">
                      Add this account to Google Authenticator, Microsoft Authenticator, Authy,
                      1Password, or KeePassXC using the setup key below, then enter a 6-digit code
                      to complete enrollment.
                    </p>
                    {mfaEnrollment.qrCode ? (
                      <div className="flex justify-center rounded border border-border bg-white p-2">
                        <img
                          src={mfaEnrollment.qrCode}
                          alt="Authenticator QR code"
                          className="h-36 w-36"
                        />
                      </div>
                    ) : null}
                    <div className="rounded border border-border bg-card px-2.5 py-2">
                      <div className="text-[11px] font-medium text-muted-foreground">
                        Manual TOTP secret (Base32)
                      </div>
                      <div className="mt-0.5 select-all break-all font-mono text-xs text-foreground">
                        {mfaEnrollment.secret}
                      </div>
                    </div>
                    <div className="rounded border border-border bg-card px-2.5 py-2">
                      <div className="text-[11px] font-medium text-muted-foreground">
                        otpauth URI
                      </div>
                      <div className="mt-0.5 select-all break-all font-mono text-[11px] text-muted-foreground">
                        {mfaEnrollment.uri}
                      </div>
                    </div>
                  </div>
                ) : !mfaVerifiedFactorId ? (
                  <div className="space-y-2.5 rounded-lg border border-border bg-muted/40 p-3.5 text-xs">
                    <p className="text-muted-foreground">
                      No verified authenticator factor is registered for this Platform Owner account yet.
                    </p>
                    <Button type="button" variant="outline" onClick={() => void handleStartMfaSetup()}>
                      Set up TOTP Authenticator
                    </Button>
                  </div>
                ) : null}

                {mfaEnrollment || mfaVerifiedFactorId ? (
                  <form onSubmit={handleVerifyMfa} className="space-y-3" noValidate>
                    <div>
                      <label htmlFor="mfa-code" className="block text-xs font-medium text-foreground">
                        6-digit authenticator code
                      </label>
                      <Input
                        id="mfa-code"
                        type="text"
                        inputMode="numeric"
                        autoComplete="one-time-code"
                        placeholder="123456"
                        maxLength={6}
                        className="mt-1 font-mono tracking-widest"
                        value={mfaCode}
                        onChange={(event) => setMfaCode(event.target.value)}
                      />
                    </div>
                    <Button type="submit" className="w-full" disabled={mfaSubmitting}>
                      {mfaSubmitting ? (
                        <><Loader2 className="h-4 w-4 animate-spin" /> Verifying MFA...</>
                      ) : (
                        "Verify MFA Code"
                      )}
                    </Button>
                  </form>
                ) : null}

                <Button
                  type="button"
                  variant="ghost"
                  className="w-full text-xs"
                  onClick={() => {
                    setSubmitError(null);
                    setMfaCode("");
                    void cancelMfa();
                  }}
                >
                  Sign out and switch account
                </Button>
              </div>
            ) : (
              <>
                <div className="rounded-lg border border-border bg-muted/40 p-3.5">
                  <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
                    <EyeOff className="h-3.5 w-3.5" />
                    Public Read-Only Demo
                  </div>
                  <p className="mt-1.5 text-[11px] leading-relaxed text-muted-foreground">
                    Explore the Khordha pilot without registration. Records may be outdated, unverified,
                    suspected or incomplete. Data modification is disabled.
                  </p>
                  {demoConfigured ? (
                    <div className="mt-3 grid gap-2 text-[11px] sm:grid-cols-2">
                      <div className="rounded border border-border bg-card px-2.5 py-2">
                        <div className="font-medium text-muted-foreground">Demo email</div>
                        <div className="mt-0.5 break-all font-mono text-foreground">{demoEmail}</div>
                      </div>
                      <div className="rounded border border-border bg-card px-2.5 py-2">
                        <div className="font-medium text-muted-foreground">Demo password</div>
                        <div className="mt-0.5 break-all font-mono text-foreground">{demoPassword}</div>
                      </div>
                    </div>
                  ) : (
                    <p className="mt-2 text-[11px] text-amber-700 dark:text-amber-300">
                      Demo credentials are awaiting deployment provisioning.
                    </p>
                  )}
                  <Button
                    type="button"
                    className="mt-3 w-full"
                    disabled={!isSupabaseConfigured || !demoConfigured || demoSubmitting}
                    onClick={() => void handleDemoLogin()}
                  >
                    {demoSubmitting ? (
                      <><Loader2 className="h-4 w-4 animate-spin" /> Opening Demo...</>
                    ) : (
                      "Explore Demo Workspace"
                    )}
                  </Button>
                </div>

                <form onSubmit={loginForm.handleSubmit(handleLogin)} className="space-y-3.5" noValidate>
                  <div>
                    <label htmlFor="login-email" className="block text-xs font-medium text-foreground">Email address</label>
                    <Input id="login-email" type="email" autoComplete="email" className="mt-1" {...loginForm.register("email")} />
                    {loginForm.formState.errors.email ? (
                      <p className="mt-1 text-[11px] text-destructive">{loginForm.formState.errors.email.message}</p>
                    ) : null}
                  </div>
                  <div>
                    <label htmlFor="login-password" className="block text-xs font-medium text-foreground">Password</label>
                    <Input id="login-password" type="password" autoComplete="current-password" className="mt-1" {...loginForm.register("password")} />
                    {loginForm.formState.errors.password ? (
                      <p className="mt-1 text-[11px] text-destructive">{loginForm.formState.errors.password.message}</p>
                    ) : null}
                  </div>
                  <Button type="submit" className="w-full" disabled={!isSupabaseConfigured || loginForm.formState.isSubmitting}>
                    {loginForm.formState.isSubmitting ? (
                      <><Loader2 className="h-4 w-4 animate-spin" /> Signing in...</>
                    ) : (
                      "Sign in"
                    )}
                  </Button>
                </form>
              </>
            )}

            <div className="border-t border-border pt-3">
              <Button variant="ghost" size="sm" asChild className="px-0 text-xs">
                <Link to="/"><ArrowLeft className="h-3.5 w-3.5" /> Back to Landing Page</Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
