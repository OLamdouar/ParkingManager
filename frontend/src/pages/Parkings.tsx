import { useQuery } from '@tanstack/react-query'
import { Plus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, type Parking } from '../api'
import { Dialog, Empty, ErrorNotice, Loading } from '../components/ui'
import { every, useAction, useParkings } from '../queries'
import { useSession } from '../session'

const normalize = (s: string) =>
  s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()

export function Parkings() {
  const { data, error, isPending, refetch } = useParkings()
  const { isAdmin } = useSession()
  const [search, setSearch] = useState('')
  const [adding, setAdding] = useState(false)
  const found = data?.filter((p) => normalize(`${p.name} ${p.address}`).includes(normalize(search.trim())))

  return (
    <>
      <header className="page-head">
        <h1>Où voulez-vous vous garer ?</h1>
        {isAdmin && (
          <button type="button" className="button button-quiet" onClick={() => setAdding(true)}>
            <Plus size={18} aria-hidden="true" /> Ajouter un parking
          </button>
        )}
      </header>
      {data && data.length > 0 && (
        <input
          type="search"
          className="search"
          aria-label="Rechercher un parking"
          placeholder="Nom ou adresse du parking"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
      )}
      {isPending && <Loading />}
      {error && !data && <ErrorNotice error={error} retry={refetch} />}
      {data?.length === 0 && (
        <Empty title="Aucun parking pour le moment">
          <p>
            {isAdmin
              ? 'Ajoutez un premier parking avec son nombre de places.'
              : "Un administrateur doit d'abord en ajouter un."}
          </p>
        </Empty>
      )}
      {data && data.length > 0 && found?.length === 0 && (
        <Empty title="Aucun résultat">
          <p>Aucun parking ne correspond à « {search} ».</p>
        </Empty>
      )}
      <ul className="signs">{found?.map((p) => <ParkingSign key={p.id} parking={p} />)}</ul>
      {adding && <AddParking onClose={() => setAdding(false)} />}
    </>
  )
}

function ParkingSign({ parking }: { parking: Parking }) {
  const { data, error } = useQuery({
    queryKey: ['availability', parking.id],
    queryFn: () => api.availability(parking.id),
    refetchInterval: every(10_000),
  })
  const counts = data?.availability
  return (
    <li>
      <Link className="sign" to={`/parkings/${parking.id}`}>
        <span className="sign-p" aria-hidden="true">
          P
        </span>
        <span className="sign-name">
          <strong>{parking.name}</strong>
          <span>{parking.address}</span>
        </span>
        <span className="sign-counts">
          {error && !counts && <span>Places libres inconnues</span>}
          {counts &&
            (['car', 'motorcycle'] as const).map(
              (type) =>
                counts[type].total > 0 && (
                  <span key={type} className={counts[type].free ? 'count' : 'count count-full'}>
                    <b>{counts[type].free || 'Complet'}</b>
                    <span>
                      {counts[type].free === 0 ? '' : counts[type].free === 1 ? 'place ' : 'places '}
                      {type === 'car' ? 'voiture' : 'moto'}
                    </span>
                  </span>
                ),
            )}
        </span>
      </Link>
    </li>
  )
}

function AddParking({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate()
  const create = useAction(api.createParking, {
    success: (p) => `Parking ${p.name} ajouté`,
    onSuccess: (p) => navigate(`/parkings/${p.id}`),
  })
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    create.mutate({
      name: String(form.get('name')).trim(),
      address: String(form.get('address')).trim(),
      car_spots: Number(form.get('car_spots')),
      motorcycle_spots: Number(form.get('motorcycle_spots')),
    })
  }
  return (
    <Dialog title="Ajouter un parking" onClose={onClose}>
      <form onSubmit={submit}>
        <label>
          Nom
          <input name="name" required maxLength={100} pattern=".*\S.*" autoFocus />
        </label>
        <label>
          Adresse
          <input name="address" required maxLength={200} pattern=".*\S.*" />
        </label>
        <div className="field-row">
          <label>
            Places voiture
            <input name="car_spots" type="number" inputMode="numeric" min={0} max={1000} defaultValue={20} required />
          </label>
          <label>
            Places moto
            <input name="motorcycle_spots" type="number" inputMode="numeric" min={0} max={1000} defaultValue={5} required />
          </label>
        </div>
        {create.error && <ErrorNotice error={create.error} />}
        <div className="actions">
          <button className="button" disabled={create.isPending}>
            Ajouter le parking
          </button>
          <button type="button" className="button button-quiet" onClick={onClose}>
            Retour
          </button>
        </div>
      </form>
    </Dialog>
  )
}
