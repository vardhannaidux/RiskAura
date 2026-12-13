import { lazy, Suspense } from "react";
import { Link, Route, Routes } from "react-router-dom";
import AppShell from "@/app/AppShell";
import { RequireAuth } from "@/app/guards";
import { Empty } from "@/components/shared/States";
import { Skeleton } from "@/components/ui/misc";

// Every page is its own chunk: the heavy libraries (Mapbox, ECharts, Cytoscape, GSAP) load only with
// the page that uses them.
const LoginPage = lazy(() => import("@/app/LoginPage"));
const ControlRoom = lazy(() => import("@/features/overview/ControlRoomPage"));
const Transactions = lazy(() => import("@/features/transactions/TransactionsPage"));
const System = lazy(() => import("@/features/system/SystemPage"));
const Cases = lazy(() => import("@/features/cases/CasesPage"));
const Investigate = lazy(() => import("@/features/investigate/InvestigatePage"));
const Graph = lazy(() => import("@/features/graph/GraphPage"));
const Models = lazy(() => import("@/features/models/ModelsPage"));
const Attacks = lazy(() => import("@/features/attacks/AttackLabPage"));
const Overview = lazy(() => import("@/pages/Overview"));

function PageLoading() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading page">
      <Skeleton className="h-7 w-56" />
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-28" />)}</div>
      <Skeleton className="h-72" />
    </div>
  );
}

const page = (el: JSX.Element) => <Suspense fallback={<PageLoading />}>{el}</Suspense>;

function NotFound() {
  return (
    <Empty title="Page not found" action={<Link to="/" className="text-sm text-primary hover:underline">Back to the control room</Link>}>
      The address does not match any page.
    </Empty>
  );
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={page(<LoginPage />)} />
      <Route element={<RequireAuth><AppShell /></RequireAuth>}>
        <Route index element={page(<ControlRoom />)} />
        <Route path="transactions" element={page(<Transactions />)} />
        <Route path="system" element={page(<System />)} />
        <Route path="cases" element={page(<Cases />)} />
        <Route path="investigate" element={page(<Investigate />)} />
        <Route path="graph" element={page(<Graph />)} />
        <Route path="models" element={page(<Models />)} />
        <Route path="attacks" element={page(<Attacks />)} />
        <Route path="overview" element={page(<Overview />)} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
