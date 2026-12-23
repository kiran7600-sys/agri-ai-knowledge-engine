"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { AlertCircle, Eye, EyeOff, Loader2, Lock, Sprout } from "lucide-react";
import {
  ApiClientError,
  clearStoredSessionToken,
  fetchAuthStatus,
  getStoredSessionToken,
  loginAdmin,
  logoutAdmin,
  setStoredSessionToken,
  subscribeUnauthorized,
  verifyAdminSession,
} from "@/lib/api-client";

type GateState =
  | "checking"
  | "open"
  | "unconfigured"
  | "login_required"
  | "backend_unreachable";

interface AdminAuthContextValue {
  authRequired: boolean;
  signOut: () => Promise<void>;
}

const AdminAuthContext = createContext<AdminAuthContextValue>({
  authRequired: false,
  signOut: async () => {},
});

export function useAdminAuth(): AdminAuthContextValue {
  return useContext(AdminAuthContext);
}

export function AdminAuthGate({ children }: { children: ReactNode }) {
  const [gateState, setGateState] = useState<GateState>("checking");
  const [authRequired, setAuthRequired] = useState(false);
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const checkSession = useCallback(async () => {
    setGateState("checking");
    setErrorMessage(null);
    try {
      const status = await fetchAuthStatus();
      setAuthRequired(status.auth_required);

      if (!status.auth_required) {
        setGateState("open");
        return;
      }

      if (!status.configured) {
        setGateState("unconfigured");
        return;
      }

      const token = getStoredSessionToken();
      if (!token) {
        setGateState("login_required");
        return;
      }

      try {
        await verifyAdminSession();
        setGateState("open");
      } catch {
        clearStoredSessionToken();
        setGateState("login_required");
      }
    } catch (err) {
      setErrorMessage(
        err instanceof Error
          ? err.message
          : "Unable to verify backend authentication status."
      );
      setGateState("backend_unreachable");
    }
  }, []);

  useEffect(() => {
    void checkSession();
  }, [checkSession]);

  useEffect(() => {
    return subscribeUnauthorized(() => {
      setErrorMessage("Your session expired. Please sign in again.");
      setGateState("login_required");
    });
  }, []);

  const handleSubmit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    if (!password.trim() || submitting) return;

    setSubmitting(true);
    setErrorMessage(null);
    try {
      const res = await loginAdmin(password);
      setStoredSessionToken(res.session_token);
      setPassword("");
      setGateState("open");
    } catch (err) {
      if (err instanceof ApiClientError) {
        setErrorMessage(err.message);
      } else {
        setErrorMessage("Sign-in failed. Please try again.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  const signOut = useCallback(async () => {
    await logoutAdmin();
    setPassword("");
    setErrorMessage(null);
    setGateState(authRequired ? "login_required" : "open");
  }, [authRequired]);

  if (gateState === "open") {
    return (
      <AdminAuthContext.Provider value={{ authRequired, signOut }}>
        {children}
      </AdminAuthContext.Provider>
    );
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-8">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
        <div className="mb-6 flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-orange-500 text-white shadow-xs">
            <Sprout className="h-6 w-6" aria-hidden="true" />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-slate-900">
              Agri AI Knowledge Engine
            </h1>
            <p className="text-xs text-slate-500">Administrator Access</p>
          </div>
        </div>

        {gateState === "checking" && (
          <div className="flex items-center justify-center gap-2.5 py-8 text-sm text-slate-600">
            <Loader2 className="h-4 w-4 animate-spin text-orange-500" />
            Checking server access...
          </div>
        )}

        {gateState === "unconfigured" && (
          <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
            <p className="font-medium">Admin login is not configured</p>
            <p className="mt-1 text-xs text-amber-800">
              Set <code className="rounded bg-amber-100 px-1 py-0.5">ADMIN_ACCESS_TOKEN</code>{" "}
              on your FastAPI backend host and reload this page.
            </p>
          </div>
        )}

        {gateState === "backend_unreachable" && (
          <div className="space-y-4">
            <div className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <p className="text-xs leading-relaxed">
                {errorMessage ?? "Unable to reach the backend API."}
              </p>
            </div>
            <button
              type="button"
              onClick={() => void checkSession()}
              className="w-full rounded-xl bg-orange-500 px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-orange-600"
            >
              Retry Connection
            </button>
          </div>
        )}

        {gateState === "login_required" && (
          <form onSubmit={handleSubmit} className="space-y-4">
            <p className="text-sm text-slate-600">
              Enter your administrator access password to continue.
            </p>

            {errorMessage && (
              <div
                role="alert"
                className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700"
              >
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{errorMessage}</span>
              </div>
            )}

            <div>
              <label
                htmlFor="admin-password"
                className="mb-1.5 block text-xs font-medium text-slate-700"
              >
                Access Password
              </label>
              <div className="relative">
                <Lock
                  className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
                  aria-hidden="true"
                />
                <input
                  id="admin-password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter admin password"
                  className="w-full rounded-xl border border-slate-300 bg-white py-2.5 pl-10 pr-10 text-base text-slate-900 placeholder-slate-400 outline-none transition focus:border-orange-500 focus:ring-2 focus:ring-orange-100 sm:text-sm"
                  required
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-md p-1 text-slate-400 hover:text-slate-600"
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? (
                    <EyeOff className="h-4 w-4" />
                  ) : (
                    <Eye className="h-4 w-4" />
                  )}
                </button>
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting || !password.trim()}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-orange-500 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-orange-600 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Signing in...
                </>
              ) : (
                "Sign In"
              )}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}
