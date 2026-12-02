import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { LandingPage } from "./pages/LandingPage";
import { AuthLoginPage } from "./pages/AuthLoginPage";
import { AdminPage } from "./pages/admin/AdminPage";
import { CitizenPage } from "./pages/citizen/CitizenPage";
import { NetworkLabPage } from "./pages/NetworkLabPage";

export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<LandingPage />} />
        <Route path="/admin/login" element={<AuthLoginPage role="ADMIN" />} />
        <Route path="/citizen/login" element={<AuthLoginPage role="CITIZEN" />} />
        <Route path="/admin/*" element={<AdminPage />} />
        <Route path="/citizen/*" element={<CitizenPage />} />
        <Route path="/network-lab" element={<NetworkLabPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
