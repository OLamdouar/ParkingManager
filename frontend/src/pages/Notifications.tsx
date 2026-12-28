import { useEffect, useState } from 'react'
import { Empty, ErrorNotice, Loading, NeedProfile, Plate } from '../components/ui'
import { lastRead, markRead, title } from '../notifications'
import { useNotifications } from '../queries'
import { useSession } from '../session'

const format = new Intl.DateTimeFormat('fr-FR', { dateStyle: 'medium', timeStyle: 'short' })

export function Notifications() {
  const { userId } = useSession()
  const { data, error, refetch } = useNotifications(userId)
  // Garde l'état « nouveau » pendant la visite, même une fois les notifications marquées lues
  const [readBefore] = useState(() => (userId ? lastRead(userId) : 0))
  useEffect(() => {
    if (userId && data) markRead(userId, data)
  }, [userId, data])

  return (
    <>
      <header className="page-head">
        <h1>Notifications</h1>
      </header>
      {userId === null ? (
        <NeedProfile reason="Les notifications concernent vos réservations." />
      ) : error && !data ? (
        <ErrorNotice error={error} retry={refetch} />
      ) : !data ? (
        <Loading />
      ) : data.length === 0 ? (
        <Empty title="Aucune notification">
          <p>Vous serez prévenu ici quand une réservation est confirmée ou annulée.</p>
        </Empty>
      ) : (
        <ul className="rows">
          {data.toReversed().map((n) => (
            <li key={n.id} className={n.id > readBefore ? 'row row-new' : 'row'}>
              <span className="row-main">
                <strong>{title(n)}</strong>
                {n.timestamp && (
                  <time className="muted" dateTime={n.timestamp}>
                    {format.format(new Date(n.timestamp))}
                  </time>
                )}
              </span>
              {n.data.plate && <Plate>{n.data.plate}</Plate>}
            </li>
          ))}
        </ul>
      )}
    </>
  )
}
