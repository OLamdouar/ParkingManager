import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, type User } from '../api'
import { Confirm, ErrorNotice, Loading } from '../components/ui'
import { useAction } from '../queries'
import { useSession } from '../session'

export function Profile() {
  const { user, userId, error, reload, selectUser } = useSession()
  if (userId === null) return <ChooseProfile />
  return (
    <>
      <header className="page-head">
        <h1>Mon profil</h1>
      </header>
      {user ? (
        <EditProfile key={user.id} user={user} />
      ) : error ? (
        <ErrorNotice error={error} retry={reload} />
      ) : (
        <Loading />
      )}
      <div className="actions">
        <button type="button" className="button button-quiet" onClick={() => selectUser(null)}>
          Changer de profil
        </button>
        {user && <DeleteProfile user={user} />}
      </div>
    </>
  )
}

function ProfileForm({
  title,
  action,
  user,
  mutation,
}: {
  title: string
  action: string
  user?: User
  mutation: { mutate: (data: Omit<User, 'id'>) => void; error: Error | null; isPending: boolean }
}) {
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    mutation.mutate({
      name: String(form.get('name')).trim(),
      email: String(form.get('email')).trim(),
    })
  }
  return (
    <form className="panel" onSubmit={submit}>
      <h2>{title}</h2>
      <label>
        Nom
        <input name="name" defaultValue={user?.name} required maxLength={100} pattern=".*\S.*" autoComplete="name" />
      </label>
      <label>
        Email
        <input name="email" type="email" defaultValue={user?.email} required maxLength={200} autoComplete="email" />
      </label>
      {mutation.error && <ErrorNotice error={mutation.error} />}
      <button className="button button-wide" disabled={mutation.isPending}>
        {action}
      </button>
    </form>
  )
}

function EditProfile({ user }: { user: User }) {
  const update = useAction((data: Omit<User, 'id'>) => api.updateUser(user.id, data), {
    success: 'Profil enregistré',
  })
  return <ProfileForm title="Mes informations" action="Enregistrer" user={user} mutation={update} />
}

function DeleteProfile({ user }: { user: User }) {
  const { selectUser } = useSession()
  const [confirming, setConfirming] = useState(false)
  const remove = useAction(() => api.deleteUser(user.id), {
    success: `Profil ${user.name} supprimé`,
    onSuccess: () => selectUser(null),
  })
  return (
    <>
      <button type="button" className="button button-text-danger" onClick={() => setConfirming(true)}>
        Supprimer mon profil
      </button>
      {confirming && (
        <Confirm
          title="Supprimer votre profil ?"
          action="Supprimer mon profil"
          pending={remove.isPending}
          error={remove.error}
          onConfirm={() => remove.mutate(undefined)}
          onClose={() => setConfirming(false)}
        >
          Vos véhicules seront supprimés et vos réservations en cours annulées.
        </Confirm>
      )}
    </>
  )
}

function ChooseProfile() {
  const { selectUser } = useSession()
  const navigate = useNavigate()
  const users = useQuery({ queryKey: ['users'], queryFn: api.users })
  const create = useAction(api.createUser, {
    success: (u) => `Profil ${u.name} créé`,
    onSuccess: (u) => {
      selectUser(u.id)
      navigate('/vehicules')
    },
  })
  return (
    <>
      <header className="page-head">
        <div>
          <h1>Qui êtes-vous ?</h1>
          <p>Version de démonstration : les profils n'ont pas de mot de passe.</p>
        </div>
      </header>
      <div className="split">
        <div>
          {users.error && <ErrorNotice error={users.error} retry={users.refetch} />}
          {users.isPending && <Loading />}
          {users.data?.length === 0 && <p>Aucun profil n'existe encore. Créez le premier.</p>}
          <ul className="rows">
            {users.data?.map((u) => (
              <li key={u.id}>
                <button
                  type="button"
                  className="row row-button"
                  onClick={() => {
                    selectUser(u.id)
                    navigate('/')
                  }}
                >
                  <span className="row-main">
                    <strong>{u.name}</strong>
                    <span className="muted">{u.email}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
        <ProfileForm title="Nouveau profil" action="Créer mon profil" mutation={create} />
      </div>
    </>
  )
}
