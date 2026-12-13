import { Lock } from "lucide-react";
import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { Empty } from "@/components/shared/States";
import { hasRole, type Role, useAuthStore } from "@/store/auth";

/** Every app route needs a session; send visitors to /login and come back afterwards. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const session = useAuthStore((s) => s.session);
  const loc = useLocation();
  if (!session) {
    const next = encodeURIComponent(loc.pathname + loc.search);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  return <>{children}</>;
}

/** Hide UI the role cannot use. The API enforces the same rule; this only avoids dead buttons. */
export function RoleGate({ need, children, fallback = null }: { need: Role; children: ReactNode; fallback?: ReactNode }) {
  const current = useAuthStore((s) => s.session?.role);
  return <>{hasRole(current, need) ? children : fallback}</>;
}

export function NeedsRole({ role }: { role: Role }) {
  return (
    <Empty icon={Lock} title={`Requires the ${role} role`}>
      Your account can view this page but not use these controls. Ask an admin for {role} access.
    </Empty>
  );
}
