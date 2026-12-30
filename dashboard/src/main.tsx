import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth'
import Layout from './components/Layout'
import '@fontsource-variable/schibsted-grotesk'
import '@fontsource/ibm-plex-sans/400.css'
import '@fontsource/ibm-plex-sans/500.css'
import '@fontsource/ibm-plex-sans/600.css'
import '@fontsource/ibm-plex-mono/400.css'
import './index.css'
import Devices from './pages/Devices'
import Events, { Blocked } from './pages/Events'
import Executive from './pages/Executive'
import Login from './pages/Login'
import MeasurementPage from './pages/Measurement'
import Performance from './pages/Performance'
import Reports from './pages/Reports'
import Sites from './pages/Sites'
import Stations from './pages/Stations'
import Whitelist from './pages/Whitelist'

function Private() {
  return useAuth().user ? <Layout /> : <Navigate to="/login" replace />
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <AuthProvider>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<Private />}>
            <Route index element={<Executive />} />
            <Route path="equipos" element={<Devices />} />
            <Route path="sedes" element={<Sites />} />
            <Route path="bloqueos" element={<Blocked />} />
            <Route path="lista-blanca" element={<Whitelist />} />
            <Route path="tiempos" element={<Performance key="t" view="tiempos" />} />
            <Route path="recursos" element={<Performance key="r" view="recursos" />} />
            <Route path="reportes" element={<Reports />} />
            <Route path="medicion" element={<MeasurementPage />} />
            <Route path="estaciones" element={<Stations />} />
            <Route path="auditoria" element={<Events />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </AuthProvider>
    </BrowserRouter>
  </StrictMode>,
)
