import { zodResolver } from "@hookform/resolvers/zod";
import { AlertCircle, ArrowLeft, CheckCircle2, KeyRound, Loader2 } from "lucide-react";
import * as React from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router-dom";
import { z } from "zod";

import { BrandMark } from "@/components/layout/BrandMark";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { useAuth } from "@/contexts/auth-context";
import { SUPABASE_CONFIG_ERROR } from "@/lib/supabase";

const requestSchema = z.object({
  email: z.string().email("Enter a valid email address"),
});

const completeSchema = z
  .object({
    password: z.string().min(8, "New password must be at least 8 characters"),
    confirmPassword: z.string().min(8, "Confirm your new password"),
  })
  .refine((vals) => vals.password === vals.confirmPassword, {
    message: "Passwords do not match",
    path: ["confirmPassword"],
  });

export function ResetPasswordPage() {
  const { isSupabaseConfigured, requestPasswordReset, completePasswordReset } = useAuth();
  const isRecoveryCallback =
    typeof window !== "undefined" && window.location.hash.includes("type=recovery");

  const [errorMsg, setErrorMsg] = React.useState<string | null>(null);
  const [successMsg, setSuccessMsg] = React.useState<string | null>(null);

  const requestForm = useForm<z.infer<typeof requestSchema>>({
    resolver: zodResolver(requestSchema),
    defaultValues: { email: "" },
  });

  const completeForm = useForm<z.infer<typeof completeSchema>>({
    resolver: zodResolver(completeSchema),
    defaultValues: { password: "", confirmPassword: "" },
  });

  const onRequest = async (values: z.infer<typeof requestSchema>) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    const res = await requestPasswordReset(values.email);
    if (res.error) {
      setErrorMsg(res.error);
      return;
    }
    setSuccessMsg("If an account exists for that email, a password reset link has been sent.");
  };

  const onComplete = async (values: z.infer<typeof completeSchema>) => {
    setErrorMsg(null);
    setSuccessMsg(null);
    const res = await completePasswordReset(values.password);
    if (res.error) {
      setErrorMsg(res.error);
      return;
    }
    setSuccessMsg("Password updated successfully. You may now sign in with your new password.");
    completeForm.reset();
  };

  return (
    <div className="gl-page gl-grid flex min-h-screen flex-col justify-center bg-background px-4 py-10">
      <div className="mx-auto w-full max-w-md space-y-5">
        <Link to="/">
          <BrandMark />
        </Link>

        <Card>
          <CardHeader>
            <div className="mb-1 flex items-center gap-2">
              <KeyRound className="h-4 w-4 text-primary" />
              <CardTitle className="text-base">
                {isRecoveryCallback ? "Set New Password" : "Reset Password"}
              </CardTitle>
            </div>
            <CardDescription>
              {isRecoveryCallback
                ? "Enter a new password for your GramLens account."
                : "Request a password recovery email via Supabase Auth."}
            </CardDescription>
          </CardHeader>

          <CardContent className="space-y-4">
            {!isSupabaseConfigured ? (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-md border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{SUPABASE_CONFIG_ERROR}</span>
              </div>
            ) : null}

            {errorMsg ? (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-md border border-red-200 bg-red-50 p-3 text-xs text-red-900"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{errorMsg}</span>
              </div>
            ) : null}

            {successMsg ? (
              <div
                role="status"
                className="flex items-start gap-2 rounded-md border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900"
              >
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{successMsg}</span>
              </div>
            ) : null}

            {isRecoveryCallback ? (
              <form onSubmit={completeForm.handleSubmit(onComplete)} className="space-y-3">
                <div>
                  <label htmlFor="new-password" className="block text-xs font-medium">
                    New password
                  </label>
                  <Input
                    id="new-password"
                    type="password"
                    className="mt-1"
                    {...completeForm.register("password")}
                  />
                  {completeForm.formState.errors.password ? (
                    <p className="mt-1 text-[11px] text-destructive">
                      {completeForm.formState.errors.password.message}
                    </p>
                  ) : null}
                </div>
                <div>
                  <label htmlFor="confirm-password" className="block text-xs font-medium">
                    Confirm password
                  </label>
                  <Input
                    id="confirm-password"
                    type="password"
                    className="mt-1"
                    {...completeForm.register("confirmPassword")}
                  />
                  {completeForm.formState.errors.confirmPassword ? (
                    <p className="mt-1 text-[11px] text-destructive">
                      {completeForm.formState.errors.confirmPassword.message}
                    </p>
                  ) : null}
                </div>
                <Button
                  type="submit"
                  className="w-full"
                  disabled={!isSupabaseConfigured || completeForm.formState.isSubmitting}
                >
                  {completeForm.formState.isSubmitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Updating...
                    </>
                  ) : (
                    "Update Password"
                  )}
                </Button>
              </form>
            ) : (
              <form onSubmit={requestForm.handleSubmit(onRequest)} className="space-y-3">
                <div>
                  <label htmlFor="reset-email" className="block text-xs font-medium">
                    Email address
                  </label>
                  <Input
                    id="reset-email"
                    type="email"
                    placeholder="planner@district.gov.in"
                    className="mt-1"
                    {...requestForm.register("email")}
                  />
                  {requestForm.formState.errors.email ? (
                    <p className="mt-1 text-[11px] text-destructive">
                      {requestForm.formState.errors.email.message}
                    </p>
                  ) : null}
                </div>
                <Button
                  type="submit"
                  className="w-full"
                  disabled={!isSupabaseConfigured || requestForm.formState.isSubmitting}
                >
                  {requestForm.formState.isSubmitting ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Sending link...
                    </>
                  ) : (
                    "Send Recovery Link"
                  )}
                </Button>
              </form>
            )}

            <div className="border-t border-border pt-3">
              <Button variant="ghost" size="sm" asChild className="px-0 text-xs">
                <Link to="/login">
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Back to Sign In
                </Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
