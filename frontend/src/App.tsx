import { Navigate, Route, Routes } from "react-router-dom";

import AppShell from "./components/AppShell";
import AnalysisPage from "./pages/AnalysisPage";
import EvaluationPage from "./pages/EvaluationPage";
import GovernancePage from "./pages/GovernancePage";
import LoginPage from "./pages/LoginPage";

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<AppShell />}>
        <Route path="/analysis" element={<AnalysisPage />} />
        <Route path="/analysis/:runId" element={<AnalysisPage />} />
        <Route path="/governance" element={<GovernancePage />} />
        <Route path="/evaluation" element={<EvaluationPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/analysis" replace />} />
    </Routes>
  );
}
