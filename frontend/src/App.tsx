import { NavLink, Route, Routes } from 'react-router-dom'
import DashboardPage from './pages/DashboardPage'
import RecordingDetailPage from './pages/RecordingDetailPage'
import RecorderPage from './pages/RecorderPage'

export default function App() {
  return (
    <div className="app-shell">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="topbar">
        <NavLink to="/" className="brand">
          Field Recorder
        </NavLink>
        <nav>
          <NavLink to="/" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`} end>
            Record
          </NavLink>
          <NavLink to="/dashboard" className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}>
            Dashboard
          </NavLink>
        </nav>
      </header>
      <Routes>
        <Route path="/" element={<RecorderPage />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="/dashboard/:id" element={<RecordingDetailPage />} />
      </Routes>
    </div>
  )
}
