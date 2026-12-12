import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useAuth } from './stores/auth'
import MainLayout from './layouts/MainLayout'
import Login from './pages/Login'
import Projects from './pages/Projects'
import Cases from './pages/Cases'
import Runs from './pages/Runs'
import RunDetail from './pages/RunDetail'
import Reports from './pages/Reports'
import Datasets from './pages/Datasets'
import Environments from './pages/Environments'
import Suites from './pages/Suites'
import Schedules from './pages/Schedules'

function RequireAuth({ children }: { children: React.ReactNode }) {
  const token = useAuth((s) => s.token)
  const location = useLocation()
  if (!token) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />
  }
  return <>{children}</>
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        path="/"
        element={
          <RequireAuth>
            <MainLayout />
          </RequireAuth>
        }
      >
        <Route index element={<Navigate to="/projects" replace />} />
        <Route path="projects" element={<Projects />} />
        <Route path="projects/:pid/cases" element={<Cases />} />
        <Route path="projects/:pid/suites" element={<Suites />} />
        <Route path="projects/:pid/runs" element={<Runs />} />
        <Route path="projects/:pid/schedules" element={<Schedules />} />
        <Route path="projects/:pid/reports" element={<Reports />} />
        <Route path="projects/:pid/datasets" element={<Datasets />} />
        <Route path="projects/:pid/environments" element={<Environments />} />
        <Route path="runs/:runId" element={<RunDetail />} />
      </Route>
      <Route path="*" element={<Navigate to="/projects" replace />} />
    </Routes>
  )
}
