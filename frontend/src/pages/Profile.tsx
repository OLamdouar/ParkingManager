import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { api, type User, type UserInput } from '../api'
import { InstallApp } from '../components/InstallApp'
import { Confirm, ErrorNotice } from '../components/ui'
import { useAction } from '../queries'
import { useSession } from '../session'

export function Profile({ user }: { user: User }) {
  const { signOut } = useSession()
  const logOut = useAction(api.logOut, {
    success: 'Vous êtes déconnecté',
    failure: 'Vous êtes toujours connecté',
    onSuccess: signOut,
  })
  return (
    <>
      <header className="page-head">
        <h1>Mon profil</h1>
      </header>
      <EditProfile key={user.id} user={user} />
      <InstallApp />
      <div className="actions">
        {user.is_admin && (
          <Link className="button" to="/billet">
            Vérifier un billet
          </Link>
        )}
        <button
          type="button"
          className="button button-quiet"
          disabled={logOut.isPending}
          onClick={() => logOut.mutate(undefined)}
        >
          Se déconnecter
        </button>
        {!user.is_admin && <DeleteAccount user={user} />}
      </div>
    </>
  )
}

function EditProfile({ user }: { user: User }) {
  const update = useAction((data: UserInput) => api.updateUser(user.id, data), {
    success: 'Profil enregistré',
  })
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    update.mutate({ name: String(form.get('name')).trim(), email: String(form.get('email')).trim() })
  }
  return (
    <form className="panel" onSubmit={submit}>
      <h2>Mes informations</h2>
      <label>
        Nom
        <input name="name" defaultValue={user.name} required maxLength={100} pattern=".*\S.*" autoComplete="name" />
      </label>
      <label>
        Email
        <input name="email" type="email" defaultValue={user.email} required maxLength={200} autoComplete="email" />
      </label>
      {update.error && <ErrorNotice error={update.error} />}
      <button className="button button-wide" disabled={update.isPending}>
        Enregistrer
      </button>
    </form>
  )
}

function DeleteAccount({ user }: { user: User }) {
  const { signOut } = useSession()
  const [confirming, setConfirming] = useState(false)
  const remove = useAction(() => api.deleteUser(user.id), {
    success: 'Votre compte est supprimé',
    onSuccess: signOut,
  })
  return (
    <>
      <button type="button" className="button button-text-danger" onClick={() => setConfirming(true)}>
        Supprimer mon compte
      </button>
      {confirming && (
        <Confirm
          title="Supprimer votre compte ?"
          action="Supprimer mon compte"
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
