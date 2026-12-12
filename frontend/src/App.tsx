import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthLoginPage } from "./pages/AuthLoginPage";
import { AdminPage } from "./pages/admin/AdminPage";

/**
 * Web application routes: Admin Command Centre ONLY.
 * Citizen Portal and Network Lab routes are removed from web navigation and direct URL access.
 * Citizens use the native AEGIS Android application; backend APIs remain intact.
 */
export function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Navigate to="/admin" replace />} />
        <Route path="/admin/login" element={<AuthLoginPage role="ADMIN" />} />
        <Route path="/admin/*" element={<AdminPage />} />
        <Route path="*" element={<Navigate to="/admin/login" replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
