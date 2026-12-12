import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router-dom";
import Layout from "@/components/Layout";
import { LiveProvider } from "@/lib/LiveProvider";

// Each page is its own chunk: the heavy libraries (Mapbox, ECharts, Cytoscape, GSAP) load only with
// the page that uses them, so the first screen appears without downloading all of them.
const ControlRoom = lazy(() => import("@/pages/ControlRoom"));
const Transactions = lazy(() => import("@/pages/Transactions"));
const Cases = lazy(() => import("@/pages/Cases"));
const Graph = lazy(() => import("@/pages/Graph"));
const Investigation = lazy(() => import("@/pages/Investigation"));
const Models = lazy(() => import("@/pages/Models"));
const Attacks = lazy(() => import("@/pages/Attacks"));
const Overview = lazy(() => import("@/pages/Overview"));

function PageLoading() {
  return (
    <div className="space-y-4" aria-busy="true" aria-label="Loading page">
      <div className="h-7 w-48 animate-pulse rounded bg-muted motion-reduce:animate-none" />
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => <div key={i} className="h-28 animate-pulse rounded-lg bg-muted/60 motion-reduce:animate-none" />)}
      </div>
      <div className="h-64 animate-pulse rounded-lg bg-muted/40 motion-reduce:animate-none" />
    </div>
  );
}

const page = (el: JSX.Element) => <Suspense fallback={<PageLoading />}>{el}</Suspense>;

export default function App() {
  return (
    <LiveProvider>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={page(<ControlRoom />)} />
          <Route path="transactions" element={page(<Transactions />)} />
          <Route path="cases" element={page(<Cases />)} />
          <Route path="graph" element={page(<Graph />)} />
          <Route path="investigate" element={page(<Investigation />)} />
          <Route path="models" element={page(<Models />)} />
          <Route path="attacks" element={page(<Attacks />)} />
          <Route path="overview" element={page(<Overview />)} />
        </Route>
      </Routes>
    </LiveProvider>
  );
}
