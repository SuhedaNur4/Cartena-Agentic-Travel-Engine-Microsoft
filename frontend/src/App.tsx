import { Link, Outlet, useLocation } from 'react-router-dom'

function Navbar() {
  const location = useLocation()

  return (
    <nav className="navbar" style={{ padding: 'var(--space-4) var(--space-8)', display: 'flex', alignItems: 'center', justifyContent: 'space-between', background: '#FFA6C9', borderBottom: '4px solid rgba(0,0,0,0.1)', boxShadow: '0 8px 0 rgba(0,0,0,0.05)', borderRadius: '0 0 var(--radius-lg) var(--radius-lg)' }}>
      <div style={{ display: 'flex', alignItems: 'center', gap: 'var(--space-3)' }}>
        <img 
          src="/cartenalogo.png" 
          alt="Cartena"
          style={{ width: '36px', height: '36px', borderRadius: '50%', objectFit: 'cover' }} 
        />
        <Link to="/" style={{ fontFamily: 'var(--font-editorial)', fontSize: '1.25rem', color: 'var(--color-text)', textDecoration: 'none' }}>
          Cartena
        </Link>
      </div>

      <div style={{ display: 'flex', gap: 'var(--space-8)', fontWeight: 600, fontSize: '0.875rem' }}>
        <Link 
          to="/" 
          style={{ 
            color: location.pathname === '/' ? '#FFFFFF' : 'rgba(255,255,255,0.7)', 
            textDecoration: 'none',
            background: location.pathname === '/' ? 'rgba(0,0,0,0.15)' : 'transparent',
            padding: '8px 16px',
            borderRadius: 'var(--radius-pill)',
            transition: 'all 0.2s',
            fontWeight: 700
          }}
        >
          Planner
        </Link>
        <Link 
          to="/my-journey" 
          style={{ 
            color: location.pathname === '/my-journey' ? '#FFFFFF' : 'rgba(255,255,255,0.7)', 
            textDecoration: 'none',
            background: location.pathname === '/my-journey' ? 'rgba(0,0,0,0.15)' : 'transparent',
            padding: '8px 16px',
            borderRadius: 'var(--radius-pill)',
            transition: 'all 0.2s',
            fontWeight: 700
          }}
        >
          My Journey
        </Link>
        <Link 
          to="/history" 
          style={{ 
            color: location.pathname === '/history' ? '#FFFFFF' : 'rgba(255,255,255,0.7)', 
            textDecoration: 'none',
            background: location.pathname === '/history' ? 'rgba(0,0,0,0.15)' : 'transparent',
            padding: '8px 16px',
            borderRadius: 'var(--radius-pill)',
            transition: 'all 0.2s',
            fontWeight: 700
          }}
        >
          History
        </Link>
      </div>
    </nav>
  )
}

export function App() {
  return (
    <div style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      <Navbar />
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column' }}>
        <Outlet />
      </div>
    </div>
  )
}
