import { Suspense, lazy } from "react";
import { Navigate, Route, Routes } from "react-router-dom";

import AppShell from "./components/AppShell";
import ErrorBoundary from "./components/ErrorBoundary";
import StateView from "./components/StateView";
import LoginPage from "./pages/LoginPage";
import RegisterPage from "./pages/RegisterPage";

const AnalysisPage = lazy(() => import("./pages/AnalysisPage"));
const EvaluationPage = lazy(() => import("./pages/EvaluationPage"));
const GovernancePage = lazy(() => import("./pages/GovernancePage"));

function PageFallback() {
  return <StateView kind="loading" title="页面加载中…" />;
}

export default function App() {
  return (
    <ErrorBoundary>
      <Suspense fallback={<PageFallback />}>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route element={<AppShell />}>
            <Route path="/analysis" element={<AnalysisPage />} />
            <Route path="/analysis/:runId" element={<AnalysisPage />} />
            <Route path="/governance" element={<GovernancePage />} />
            <Route path="/evaluation" element={<EvaluationPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/analysis" replace />} />
        </Routes>
      </Suspense>
    </ErrorBoundary>
  );
}
