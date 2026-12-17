import { BrowserRouter, Routes, Route, Link, NavLink, Navigate, useNavigate } from 'react-router-dom'
import { useState } from 'react'
import { PendingUpload, usePendingUpload } from './upload'
import { useQueryClient } from '@tanstack/react-query'
import { BookOpenText, Menu, X, LogOut } from 'lucide-react'
import { Toaster } from 'react-hot-toast'
import HomePage from './pages/HomePage'
import DocumentsPage from './pages/DocumentsPage'
import ChatPage from './pages/ChatPage'
import LoginPage from './pages/LoginPage'
import RegisterPage from './pages/RegisterPage'
import AboutPage from './pages/AboutPage'
import PricingPage from './pages/PricingPage'
import GroupsPage from './pages/GroupsPage'

function Nav() {
  const [open, setOpen] = useState(false)
  const navigate = useNavigate()
  const qc = useQueryClient()
  const { setFile } = usePendingUpload()
  const signed = Boolean(localStorage.getItem('token'))
  return (
    <header
      className="topbar"
      onKeyDown={(e) => {
        if (e.key === 'Escape') setOpen(false)
      }}
      onClick={(e) => {
        if ((e.target as Element).closest('a')) setOpen(false)
      }}
    >
      <Link to="/" className="brand">
        <BookOpenText size={30} />
        AskTheDocs
      </Link>
      <nav className={open ? 'visible' : ''}>
        {['Home', 'Documents', 'Chat', 'Groups', 'About'].map((label) => (
          <NavLink key={label} to={label === 'Home' ? '/' : '/' + label.toLowerCase()}>
            {label}
          </NavLink>
        ))}
      </nav>
      <div className="account">
        {signed ? (
          <button
            className="action"
            onClick={() => {
              localStorage.removeItem('token')
              qc.clear()
              setFile(null)
              setOpen(false)
              navigate('/login')
            }}
          >
            <LogOut size={16} />
            Log out
          </button>
        ) : (
          <>
            <Link to="/login">Sign in</Link>
            <Link className="action" to="/register">
              Register
            </Link>
          </>
        )}
        <button
          className="menu"
          aria-label="Toggle navigation"
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {open ? <X /> : <Menu />}
        </button>
      </div>
    </header>
  )
}

function PrivateRoute({ children }: { children: React.ReactNode }) {
  const token = localStorage.getItem('token')
  if (!token) return <Navigate to="/login" state={{ reason: 'auth' }} replace />
  return <>{children}</>
}

export default function App() {
  const [file, setFile] = useState<File | null>(null)
  return (
    <PendingUpload.Provider value={{ file, setFile }}>
      <BrowserRouter>
        <div className="h-dvh bg-[#fafbf8] flex flex-col overflow-hidden">
          <Nav />
          <main className="min-h-0 flex-1 flex flex-col overflow-auto">
            <Routes>
              <Route path="/" element={<HomePage />} />
              <Route
                path="/documents"
                element={
                  <PrivateRoute>
                    <DocumentsPage />
                  </PrivateRoute>
                }
              />
              <Route
                path="/chat"
                element={
                  <PrivateRoute>
                    <ChatPage />
                  </PrivateRoute>
                }
              />
              <Route path="/login" element={<LoginPage />} />
              <Route path="/register" element={<RegisterPage />} />
              <Route
                path="/groups"
                element={
                  <PrivateRoute>
                    <GroupsPage />
                  </PrivateRoute>
                }
              />
              <Route path="/about" element={<AboutPage />} />
              <Route path="/pricing" element={<PricingPage />} />
            </Routes>
          </main>
          <Toaster position="top-right" toastOptions={{ duration: 3000 }} />
        </div>
      </BrowserRouter>
    </PendingUpload.Provider>
  )
}
