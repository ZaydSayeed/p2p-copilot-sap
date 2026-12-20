import {
  Avatar,
  List,
  ListItemStandard,
  ResponsivePopover,
  ShellBar,
  SideNavigation,
  SideNavigationItem,
} from '@ui5/webcomponents-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { ROLES, currentRole } from './api'
import Audit from './pages/Audit'
import Copilot from './pages/Copilot'
import InvoicePage from './pages/InvoicePage'
import Overview from './pages/Overview'
import Queue from './pages/Queue'
import Suppliers from './pages/Suppliers'

const NAV = [
  { path: '/', text: 'Overview', icon: 'home' },
  { path: '/queue', text: 'Exceptions queue', icon: 'alert' },
  { path: '/copilot', text: 'Copilot', icon: 'discussion-2' },
  { path: '/suppliers', text: 'Supplier scorecards', icon: 'supplier' },
  { path: '/audit', text: 'Audit log', icon: 'history' },
]

export default function App() {
  const navigate = useNavigate()
  const location = useLocation()
  const queryClient = useQueryClient()
  const [role, setRole] = useState(currentRole())
  const [menuOpen, setMenuOpen] = useState(false)
  const [opener, setOpener] = useState<HTMLElement | undefined>(undefined)

  const active = NAV.slice().reverse().find((n) =>
    n.path === '/' ? location.pathname === '/' : location.pathname.startsWith(n.path),
  ) ?? (location.pathname.startsWith('/invoices') ? NAV[1] : NAV[0])

  const initials = role.label.split(' ').map((w) => w[0]).join('').slice(0, 2).toUpperCase()

  return (
    <div className="shell">
      <ShellBar
        primaryTitle="P2P Copilot"
        secondaryTitle={`SAP S/4HANA procure-to-pay, signed in as ${role.label}`}
        profile={<Avatar initials={initials} />}
        onProfileClick={(e) => { setOpener(e.detail.targetRef as HTMLElement); setMenuOpen(true) }}
        onLogoClick={() => navigate('/')}
      />
      <ResponsivePopover
        open={menuOpen}
        opener={opener}
        onClose={() => setMenuOpen(false)}
        headerText="Switch role (demo sign-in)"
      >
        <List
          onItemClick={(e) => {
            const picked = ROLES.find((r) => r.role === (e.detail.item as HTMLElement).dataset.role)
            if (picked) {
              localStorage.setItem('role', picked.role)
              setRole(picked)
              queryClient.invalidateQueries()
            }
            setMenuOpen(false)
          }}
        >
          {ROLES.map((r) => (
            <ListItemStandard
              key={r.role}
              data-role={r.role}
              description={r.user}
              selected={r.role === role.role}
            >
              {r.label}
            </ListItemStandard>
          ))}
        </List>
      </ResponsivePopover>
      <div className="body">
        <SideNavigation
          onSelectionChange={(e) => navigate((e.detail.item as HTMLElement).dataset.path ?? '/')}
        >
          {NAV.map((n) => (
            <SideNavigationItem
              key={n.path}
              text={n.text}
              icon={n.icon}
              data-path={n.path}
              selected={n.path === active.path}
            />
          ))}
        </SideNavigation>
        <main className="content">
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/queue" element={<Queue />} />
            <Route path="/invoices/:invoice/:year" element={<InvoicePage key={role.role} />} />
            <Route path="/copilot" element={<Copilot />} />
            <Route path="/suppliers" element={<Suppliers />} />
            <Route path="/audit" element={<Audit />} />
          </Routes>
        </main>
      </div>
    </div>
  )
}
