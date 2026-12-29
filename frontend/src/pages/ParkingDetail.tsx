import { useQuery } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api, ApiError, newRequestKey, type Parking, type Spot } from '../api'
import { LotMap } from '../components/LotMap'
import { Confirm, Empty, ErrorNotice, Loading, Plate, SignInLink } from '../components/ui'
import { every, useAction, useReservations, useVehicles } from '../queries'
import { isTemporary } from '../retry'
import { useSession } from '../session'

export function ParkingDetail() {
  const id = Number(useParams().id)
  const { userId, isAdmin } = useSession()
  const [wantsToManage, setManaging] = useState(false)
  const managing = isAdmin && wantsToManage
  const parking = useQuery({ queryKey: ['parking', id], queryFn: () => api.parking(id) })
  const spots = useQuery({
    queryKey: ['spots', id],
    queryFn: () => api.spots(id),
    refetchInterval: every(5_000),
  })
  const reservations = useReservations(userId)
  const toggle = useAction(
    (spot: Spot) => api.setSpotStatus(spot.id, spot.status === 'free' ? 'occupied' : 'free'),
    {
      success: (s) => `Place ${s.number} ${s.status === 'free' ? 'libre' : 'occupée'}`,
      failure: 'Place non modifiée',
    },
  )

  if (parking.error instanceof ApiError && [404, 422].includes(parking.error.status))
    return (
      <Empty title="Ce parking n'existe pas">
        <p>Il a peut-être été supprimé.</p>
        <Link className="button" to="/">
          Voir les parkings
        </Link>
      </Empty>
    )
  const error = parking.error ?? spots.error
  if (error && !(parking.data && spots.data))
    return (
      <ErrorNotice
        error={error}
        retry={() => {
          parking.refetch()
          spots.refetch()
        }}
      />
    )
  if (!parking.data || !spots.data) return <Loading />

  const mine = new Set(reservations.data?.map((r) => r.spot_id))
  return (
    <>
      <Link className="back" to="/">
        <ArrowLeft size={18} aria-hidden="true" /> Tous les parkings
      </Link>
      <header className="page-head">
        <div>
          <h1>{parking.data.name}</h1>
          <p>{parking.data.address}</p>
        </div>
        {isAdmin && (
          <button
            type="button"
            className="button button-quiet"
            aria-pressed={managing}
            onClick={() => setManaging(!managing)}
          >
            {managing ? 'Terminer' : 'Gérer ce parking'}
          </button>
        )}
      </header>
      <div className="detail">
        <aside className="panel">
          {managing ? (
            <Manage parking={parking.data} />
          ) : (
            <Reserve parking={parking.data} spots={spots.data} />
          )}
        </aside>
        <div>
          {spots.data.length ? (
            <LotMap
              spots={spots.data}
              mySpotIds={mine}
              onToggle={managing ? (spot) => toggle.mutate(spot) : undefined}
            />
          ) : (
            <Empty title="Ce parking n'a aucune place" />
          )}
          <ul className="legend">
            <li className="key-free">Libre</li>
            <li className="key-reserved">Réservée</li>
            <li className="key-occupied">Occupée</li>
            <li className="key-mine">Votre place</li>
          </ul>
        </div>
      </div>
    </>
  )
}

function Reserve({ parking, spots }: { parking: Parking; spots: Spot[] }) {
  const { userId } = useSession()
  const vehicles = useVehicles(userId)
  const reservations = useReservations(userId)
  const [picked, setPicked] = useState<number | null>(null)
  // La même demande garde sa clé tant que son résultat est inconnu : si la première a abouti
  // sans que la réponse arrive, la suivante renvoie la même réservation.
  const request = useRef<{ vehicleId: number; key: string } | null>(null)
  const reserve = useAction(
    (r: { vehicleId: number; key: string }) =>
      api.reserve(parking.id, r.vehicleId, r.key),
    { success: (r) => `Place ${r.spot_number} réservée`, repeatable: true },
  )
  function submit(vehicleId: number) {
    const sameRequest = request.current?.vehicleId === vehicleId && isTemporary(reserve.error)
    if (!sameRequest) request.current = { vehicleId, key: newRequestKey() }
    reserve.mutate(request.current!)
  }

  if (userId === null)
    return (
      <>
        <h2>Réserver une place</h2>
        <p>Il faut un compte et un véhicule pour réserver.</p>
        <SignInLink wide />
      </>
    )
  if (vehicles.error && !vehicles.data)
    return <ErrorNotice error={vehicles.error} retry={vehicles.refetch} />
  if (reservations.error && !reservations.data)
    return <ErrorNotice error={reservations.error} retry={reservations.refetch} />
  if (!vehicles.data || !reservations.data) return <Loading />
  if (vehicles.data.length === 0)
    return (
      <>
        <h2>Réserver une place</h2>
        <p>Ajoutez votre véhicule : la place attribuée dépend de son type.</p>
        <Link className="button button-wide" to="/vehicules">
          Ajouter un véhicule
        </Link>
      </>
    )

  const options = vehicles.data.map((vehicle) => {
    const booked = reservations.data.find((r) => r.vehicle_id === vehicle.id)
    const full = !spots.some((s) => s.vehicle_type === vehicle.vehicle_type && s.status === 'free')
    const blocked = booked
      ? booked.parking_id === parking.id
        ? `Place ${booked.spot_number} réservée ici`
        : 'Déjà réservé dans un autre parking'
      : full
        ? `Aucune place ${vehicle.vehicle_type === 'car' ? 'voiture' : 'moto'} libre`
        : null
    return { vehicle, blocked }
  })
  const available = options.filter((o) => !o.blocked)
  const selected = available.find((o) => o.vehicle.id === picked) ?? available[0]

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        if (selected) submit(selected.vehicle.id)
      }}
    >
      <h2>Réserver une place</h2>
      <fieldset>
        <legend>Avec quel véhicule ?</legend>
        {options.map(({ vehicle, blocked }) => (
          <label key={vehicle.id} className="choice">
            <input
              type="radio"
              name="vehicle"
              disabled={blocked !== null}
              checked={selected?.vehicle.id === vehicle.id}
              onChange={() => setPicked(vehicle.id)}
            />
            <Plate>{vehicle.plate}</Plate>
            {blocked && <span className="choice-note">{blocked}</span>}
          </label>
        ))}
      </fieldset>
      {reserve.error && <ErrorNotice error={reserve.error} />}
      <button className="button button-wide" disabled={!selected || reserve.isPending}>
        {!reserve.isPending
          ? 'Réserver une place'
          : reserve.failureCount > 0
            ? 'Nouvelle tentative…'
            : 'Réservation…'}
      </button>
      {options.some((o) => o.blocked?.includes('réservé')) && (
        <Link to="/reservations">Voir mes réservations</Link>
      )}
    </form>
  )
}

function Manage({ parking }: { parking: Parking }) {
  const navigate = useNavigate()
  const [deleting, setDeleting] = useState(false)
  const update = useAction(
    (data: Pick<Parking, 'name' | 'address'>) => api.updateParking(parking.id, data),
    { success: 'Parking enregistré' },
  )
  const remove = useAction(() => api.deleteParking(parking.id), {
    success: `Parking ${parking.name} supprimé`,
    onSuccess: () => navigate('/', { replace: true }),
  })
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    update.mutate({
      name: String(form.get('name')).trim(),
      address: String(form.get('address')).trim(),
    })
  }
  return (
    <>
      <form onSubmit={submit}>
        <h2>Gérer ce parking</h2>
        <p>Touchez une place du plan pour la marquer occupée ou libre.</p>
        <label>
          Nom
          <input name="name" defaultValue={parking.name} required maxLength={100} pattern=".*\S.*" />
        </label>
        <label>
          Adresse
          <input name="address" defaultValue={parking.address} required maxLength={200} pattern=".*\S.*" />
        </label>
        {update.error && <ErrorNotice error={update.error} />}
        <button className="button button-wide" disabled={update.isPending}>
          Enregistrer
        </button>
      </form>
      <button type="button" className="button button-text-danger button-wide" onClick={() => setDeleting(true)}>
        Supprimer ce parking
      </button>
      {deleting && (
        <Confirm
          title={`Supprimer ${parking.name} ?`}
          action="Supprimer ce parking"
          pending={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate(undefined)}
          onClose={() => setDeleting(false)}
        >
          Ses places seront supprimées et ses réservations en cours annulées. Les personnes concernées
          recevront une notification.
        </Confirm>
      )}
    </>
  )
}
