import { Bell, CarFront, CircleUser, SquareParking, Ticket } from 'lucide-react'
import { useEffect } from 'react'
import { Link, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { ConnectionStatus } from './components/ConnectionStatus'
import { Empty } from './components/ui'
import { unreadCount } from './notifications'
import { Notifications } from './pages/Notifications'
import { ParkingDetail } from './pages/ParkingDetail'
import { Parkings } from './pages/Parkings'
import { Profile } from './pages/Profile'
import { Reservations } from './pages/Reservations'
import { SignIn } from './pages/SignIn'
import { TicketCheck } from './pages/TicketCheck'
import { Vehicles } from './pages/Vehicles'
import { useNotifications } from './queries'
import { useSession } from './session'

export function App() {
  const { pathname } = useLocation()
  const { user, userId } = useSession()
  const notifications = useNotifications(userId)
  const onNotifications = pathname === '/notifications'
  const unread =
    userId && notifications.data && !onNotifications ? unreadCount(userId, notifications.data) : 0

  useEffect(() => {
    window.scrollTo(0, 0)
  }, [pathname])

  return (
    <>
      <a className="skip" href="#contenu">
        Aller au contenu
      </a>
      <header className="topbar">
        <Link className="brand" to="/">
          <span className="sign-p" aria-hidden="true">
            P
          </span>
          ParkingManager
        </Link>
        <NavLink className="profile-link" to="/profil">
          <CircleUser size={22} aria-hidden="true" />
          <span>{user?.name ?? 'Se connecter'}</span>
        </NavLink>
      </header>
      <nav className="tabs" aria-label="Navigation principale">
        <NavLink to="/" className={pathname.startsWith('/parkings') ? 'active' : undefined} end>
          <SquareParking aria-hidden="true" />
          Parkings
        </NavLink>
        <NavLink to="/reservations">
          <Ticket aria-hidden="true" />
          Réservations
        </NavLink>
        <NavLink to="/vehicules">
          <CarFront aria-hidden="true" />
          Véhicules
        </NavLink>
        <NavLink to="/notifications">
          <Bell aria-hidden="true" />
          Notifications
          {unread > 0 && (
            <span className="badge">
              {unread}
              <span className="visually-hidden"> non lues</span>
            </span>
          )}
        </NavLink>
      </nav>
      <main id="contenu" tabIndex={-1}>
        <ConnectionStatus />
        <Routes>
          <Route path="/" element={<Parkings />} />
          <Route path="/parkings/:id" element={<ParkingDetail />} />
          <Route path="/reservations" element={<Reservations key={userId} />} />
          <Route path="/billet/:code?" element={<TicketCheck />} />
          <Route path="/vehicules" element={<Vehicles key={userId} />} />
          <Route path="/notifications" element={<Notifications key={userId} />} />
          <Route path="/profil" element={user ? <Profile user={user} /> : <SignIn />} />
          <Route
            path="*"
            element={
              <Empty title="Cette page n'existe pas">
                <Link className="button" to="/">
                  Voir les parkings
                </Link>
              </Empty>
            }
          />
        </Routes>
      </main>
    </>
  )
}
