import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { api, ApiError } from '../api'
import { readable } from '../components/Ticket'
import { Empty, ErrorNotice, Loading, NeedSignIn, Plate, VEHICLE_LABEL } from '../components/ui'
import { useParkings } from '../queries'
import { useSession } from '../session'

/** Page ouverte par le QR code. Un administrateur y vérifie un billet, comme à l'entrée du parking. */
export function TicketCheck() {
  const code = (useParams().code ?? '').toUpperCase()
  const { userId, isAdmin } = useSession()
  const navigate = useNavigate()
  const [typed, setTyped] = useState('')
  const parkings = useParkings()
  const { data, error, refetch } = useQuery({
    queryKey: ['ticket', code],
    queryFn: () => api.ticket(code),
    enabled: isAdmin && code !== '',
    gcTime: 0, // toujours redemander : la réservation a pu être annulée
  })

  return (
    <>
      <header className="page-head">
        <h1>Vérifier un billet</h1>
      </header>
      {userId === null ? (
        <NeedSignIn reason="Seuls les administrateurs peuvent vérifier un billet." />
      ) : !isAdmin ? (
        <Empty title="Réservé aux administrateurs">
          <p>Ce billet se vérifie à l'entrée du parking. Le vôtre est dans vos réservations.</p>
        </Empty>
      ) : (
        <>
          <div aria-live="polite">
            {code === '' ? null : error instanceof ApiError && error.status === 404 ? (
              <div className="panel ticket-result ticket-refused">
                <h2>Billet non valable</h2>
                <p>{readable(code)} ne correspond à aucune réservation en cours. Elle a peut-être été annulée.</p>
              </div>
            ) : error ? (
              <ErrorNotice error={error} retry={refetch} />
            ) : !data ? (
              <Loading />
            ) : (
              <div className="panel ticket-result ticket-accepted">
                <h2>Billet valable</h2>
                <p>{parkings.data?.find((p) => p.id === data.parking_id)?.name ?? 'Parking'}</p>
                <div className="ticket-facts">
                  <span className="spot-number">
                    <span>Place</span>
                    <b>{data.spot_number}</b>
                  </span>
                  <Plate>{data.plate}</Plate>
                  <span>{VEHICLE_LABEL[data.vehicle_type]}</span>
                </div>
              </div>
            )}
          </div>
          <form
            className="panel"
            onSubmit={(e) => {
              e.preventDefault()
              navigate(`/billet/${typed.replace(/\s/g, '')}`)
              setTyped('')
            }}
          >
            <label>
              Code écrit sous le QR code
              <input
                value={typed}
                onChange={(e) => setTyped(e.target.value)}
                required
                pattern="(\s*[0-9A-Fa-f]){12}\s*"
                title="12 caractères : chiffres et lettres de A à F"
                autoComplete="off"
                autoCapitalize="characters"
              />
            </label>
            <button className="button button-wide">Vérifier</button>
          </form>
        </>
      )}
    </>
  )
}
