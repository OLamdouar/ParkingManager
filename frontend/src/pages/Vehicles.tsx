import { useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { api, type Vehicle, type VehicleType } from '../api'
import { Confirm, Empty, ErrorNotice, Loading, NeedProfile, Plate, VEHICLE_LABEL } from '../components/ui'
import { useAction, useReservations, useVehicles } from '../queries'
import { useSession } from '../session'

export function Vehicles() {
  const { userId } = useSession()
  const { data, error, refetch } = useVehicles(userId)
  const reservations = useReservations(userId)
  const queryClient = useQueryClient()
  const [deleting, setDeleting] = useState<Vehicle | null>(null)
  const remove = useAction((v: Vehicle) => api.deleteVehicle(v.id), {
    success: (_, v) => `Véhicule ${v.plate} supprimé`,
    onSuccess: () => {
      setDeleting(null)
      // Le service Parkings annule la réservation un instant après, quand il reçoit l'événement
      setTimeout(() => queryClient.invalidateQueries(), 1_500)
    },
  })
  const booking = (v: Vehicle) => reservations.data?.find((r) => r.vehicle_id === v.id)

  return (
    <>
      <header className="page-head">
        <h1>Mes véhicules</h1>
      </header>
      {userId === null ? (
        <NeedProfile reason="Vos véhicules sont liés à votre profil." />
      ) : (
        <div className="split">
          <div>
            {error && !data ? (
              <ErrorNotice error={error} retry={refetch} />
            ) : !data ? (
              <Loading />
            ) : data.length === 0 ? (
              <Empty title="Aucun véhicule">
                <p>Ajoutez une voiture ou une moto pour pouvoir réserver.</p>
              </Empty>
            ) : (
              <ul className="rows">
                {data.map((v) => (
                  <li key={v.id} className="row">
                    <span className="row-main">
                      <Plate>{v.plate}</Plate>
                      <span className="muted">
                        {VEHICLE_LABEL[v.vehicle_type]}
                        {booking(v) && `, place ${booking(v)!.spot_number} réservée`}
                      </span>
                    </span>
                    <button
                      type="button"
                      className="button button-text-danger"
                      onClick={() => {
                        remove.reset()
                        setDeleting(v)
                      }}
                    >
                      Supprimer
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
          <AddVehicle userId={userId} />
        </div>
      )}
      {deleting && (
        <Confirm
          title={`Supprimer ${deleting.plate} ?`}
          action="Supprimer le véhicule"
          pending={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate(deleting)}
          onClose={() => setDeleting(null)}
        >
          {booking(deleting)
            ? `Sa réservation de la place ${booking(deleting)!.spot_number} sera annulée.`
            : reservations.data
              ? "Vous pourrez l'ajouter à nouveau plus tard."
              : "S'il a une réservation en cours, elle sera annulée."}
        </Confirm>
      )}
    </>
  )
}

function AddVehicle({ userId }: { userId: number }) {
  const form = useRef<HTMLFormElement>(null)
  const add = useAction(
    (data: Pick<Vehicle, 'plate' | 'vehicle_type'>) => api.addVehicle(userId, data),
    {
      success: (v) => `Véhicule ${v.plate} ajouté`,
      onSuccess: () => form.current?.reset(),
    },
  )
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    add.mutate({
      plate: String(data.get('plate')).trim(),
      vehicle_type: data.get('vehicle_type') as VehicleType,
    })
  }
  return (
    <form ref={form} className="panel" onSubmit={submit}>
      <h2>Ajouter un véhicule</h2>
      <label>
        Plaque d'immatriculation
        <input
          name="plate"
          className="plate-input"
          required
          minLength={3}
          maxLength={15}
          pattern="\s*\S.*\S\s*"
          placeholder="AB-123-CD"
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
        />
      </label>
      <fieldset className="segmented">
        <legend>Type</legend>
        <label>
          <input type="radio" name="vehicle_type" value="car" defaultChecked />
          <span>Voiture</span>
        </label>
        <label>
          <input type="radio" name="vehicle_type" value="motorcycle" />
          <span>Moto</span>
        </label>
      </fieldset>
      {add.error && <ErrorNotice error={add.error} />}
      <button className="button button-wide" disabled={add.isPending}>
        Ajouter le véhicule
      </button>
    </form>
  )
}
