import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { AdminPage } from "./pages/AdminPage";
import { DashboardPage } from "./pages/DashboardPage";
import { InvestigationPage } from "./pages/InvestigationPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { LoginPage } from "./pages/LoginPage";
import { PRDsPage } from "./pages/PRDsPage";
import { ScenarioLabPage } from "./pages/ScenarioLabPage";
import { WorkflowsPage } from "./pages/WorkflowsPage";
import { WorkspacePage } from "./pages/WorkspacePage";

function ProtectedRoutes() {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-sm text-slate-500">
        Loading ResolveOps...
      </div>
    );
  }

  if (!user) {
    return <LoginPage />;
  }

  return (
    <Layout>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/workspace" element={<WorkspacePage />} />
        <Route path="/workspace/:conversationId" element={<WorkspacePage />} />
        <Route path="/investigations" element={<InvestigationPage />} />
        <Route path="/investigations/:issueId" element={<InvestigationPage />} />
        <Route path="/prds" element={<PRDsPage />} />
        <Route path="/prds/:prdId" element={<PRDsPage />} />
        <Route path="/workflows" element={<WorkflowsPage />} />
        <Route path="/knowledge" element={<KnowledgePage />} />
        <Route path="/scenarios" element={<ScenarioLabPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <ProtectedRoutes />
      </BrowserRouter>
    </AuthProvider>
  );
}
