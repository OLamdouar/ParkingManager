import { useState } from 'react'
import { Link } from 'react-router-dom'
import { api, type Reservation } from '../api'
import { Confirm, Empty, ErrorNotice, Loading, NeedProfile, Plate } from '../components/ui'
import { useAction, useParkings, useReservations } from '../queries'
import { useSession } from '../session'

export function Reservations() {
  const { userId } = useSession()
  const { data, error, refetch } = useReservations(userId)
  const parkings = useParkings()
  const [cancelling, setCancelling] = useState<Reservation | null>(null)
  const cancel = useAction((r: Reservation) => api.cancelReservation(r.id), {
    success: (_, r) => `Réservation annulée, la place ${r.spot_number} est libre`,
    onSuccess: () => setCancelling(null),
  })
  const parkingName = (id: number) => parkings.data?.find((p) => p.id === id)?.name ?? 'Parking'

  return (
    <>
      <header className="page-head">
        <h1>Mes réservations</h1>
      </header>
      {userId === null ? (
        <NeedProfile reason="Vos réservations sont liées à votre profil." />
      ) : error && !data ? (
        <ErrorNotice error={error} retry={refetch} />
      ) : !data ? (
        <Loading />
      ) : data.length === 0 ? (
        <Empty title="Aucune réservation en cours">
          <p>Choisissez un parking pour réserver une place.</p>
          <Link className="button" to="/">
            Voir les parkings
          </Link>
        </Empty>
      ) : (
        <ul className="rows">
          {data.map((r) => (
            <li key={r.id} className="row">
              <span className="spot-number">
                <span>Place</span>
                <b>{r.spot_number}</b>
              </span>
              <span className="row-main">
                <Link to={`/parkings/${r.parking_id}`}>{parkingName(r.parking_id)}</Link>
                <Plate>{r.plate}</Plate>
              </span>
              <button type="button" className="button button-text-danger" onClick={() => { cancel.reset(); setCancelling(r) }}>
                Annuler
              </button>
            </li>
          ))}
        </ul>
      )}
      {cancelling && (
        <Confirm
          title="Annuler cette réservation ?"
          action="Annuler la réservation"
          pending={cancel.isPending}
          error={cancel.error}
          onConfirm={() => cancel.mutate(cancelling)}
          onClose={() => setCancelling(null)}
        >
          La place {cancelling.spot_number} du parking {parkingName(cancelling.parking_id)} sera
          proposée à quelqu'un d'autre.
        </Confirm>
      )}
    </>
  )
}
