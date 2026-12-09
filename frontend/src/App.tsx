import { Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import Landing from "./pages/Landing";
import Dashboard from "./pages/Dashboard";
import NewCase from "./pages/NewCase";
import CasePage from "./pages/CasePage";

export default function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/dashboard" element={<Dashboard />} />
        <Route path="/new" element={<NewCase />} />
        <Route path="/cases/:id" element={<CasePage />} />
        <Route path="*" element={<div className="p-10 text-center">Page not found.</div>} />
      </Routes>
    </Layout>
  );
}
