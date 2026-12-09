import { ReactNode } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Layout } from "./components/Layout";
import { useAuth } from "./auth";
import AuthPage from "./pages/AuthPage";
import Landing from "./pages/Landing";
import Dashboard from "./pages/Dashboard";
import NewCase from "./pages/NewCase";
import CasePage from "./pages/CasePage";

function ProtectedRoute({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const location = useLocation();
  return user ? <>{children}</> : <Navigate to="/auth" replace state={{ from: location }} />;
}

export default function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/auth" element={<AuthPage />} />
        <Route path="/dashboard" element={<ProtectedRoute><Dashboard /></ProtectedRoute>} />
        <Route path="/new" element={<ProtectedRoute><NewCase /></ProtectedRoute>} />
        <Route path="/cases/:id" element={<ProtectedRoute><CasePage /></ProtectedRoute>} />
        <Route path="*" element={<div className="p-10 text-center">Page not found.</div>} />
      </Routes>
    </Layout>
  );
}
