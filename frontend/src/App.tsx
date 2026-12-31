import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AuthProvider, useAuth } from "./lib/auth";
import { CopilotPage } from "./pages/CopilotPage";
import { DocumentsPage } from "./pages/DocumentsPage";
import { EvalLabPage } from "./pages/EvalLabPage";
import { LandingPage } from "./pages/LandingPage";
import { LoginPage } from "./pages/LoginPage";
import { OverviewPage } from "./pages/OverviewPage";
import { RecordsPage } from "./pages/RecordsPage";
import { SettingsPage } from "./pages/SettingsPage";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function ProtectedAppShell() {
  const { persona, ready } = useAuth();
  const location = useLocation();

  if (!ready) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#f6f8fa] text-sm text-slate-600">
        Connecting to Centsure…
      </div>
    );
  }
  if (!persona) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }
  return (
    <Layout>
      <Outlet />
    </Layout>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Routes>
            <Route path="/" element={<LandingPage />} />
            <Route path="/login" element={<LoginPage />} />

            <Route path="/app" element={<ProtectedAppShell />}>
              <Route index element={<OverviewPage />} />
              <Route path="documents" element={<DocumentsPage />} />
              <Route path="records" element={<RecordsPage />} />
              <Route path="copilot" element={<CopilotPage />} />
              <Route path="eval" element={<EvalLabPage />} />
              <Route path="settings" element={<SettingsPage />} />
            </Route>

            {/* Legacy redirects */}
            <Route path="/documents" element={<Navigate to="/app/documents" replace />} />
            <Route path="/records" element={<Navigate to="/app/records" replace />} />
            <Route path="/copilot" element={<Navigate to="/app/copilot" replace />} />
            <Route path="/eval" element={<Navigate to="/app/eval" replace />} />
            <Route path="/settings" element={<Navigate to="/app/settings" replace />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
