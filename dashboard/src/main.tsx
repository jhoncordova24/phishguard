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
import Events from './pages/Events'
import Executive from './pages/Executive'
import Login from './pages/Login'
import MeasurementPage from './pages/Measurement'
import Performance from './pages/Performance'
import Stations from './pages/Stations'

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
            <Route path="desempeno" element={<Performance />} />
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
