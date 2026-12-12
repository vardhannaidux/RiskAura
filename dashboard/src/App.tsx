import { Route, Routes } from "react-router-dom";
import Layout from "@/components/Layout";
import { LiveProvider } from "@/lib/LiveProvider";
import Attacks from "@/pages/Attacks";
import Cases from "@/pages/Cases";
import ControlRoom from "@/pages/ControlRoom";
import Overview from "@/pages/Overview";
import Graph from "@/pages/Graph";
import Investigation from "@/pages/Investigation";
import Models from "@/pages/Models";
import Transactions from "@/pages/Transactions";

export default function App() {
  return (
    <LiveProvider>
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<ControlRoom />} />
        <Route path="transactions" element={<Transactions />} />
        <Route path="cases" element={<Cases />} />
        <Route path="graph" element={<Graph />} />
        <Route path="investigate" element={<Investigation />} />
        <Route path="models" element={<Models />} />
        <Route path="attacks" element={<Attacks />} />
        <Route path="overview" element={<Overview />} />
      </Route>
    </Routes>
    </LiveProvider>
  );
}
