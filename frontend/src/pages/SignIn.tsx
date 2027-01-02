import { useState, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { api, type User } from '../api'
import { InstallApp } from '../components/InstallApp'
import { ErrorNotice } from '../components/ui'
import { useAction } from '../queries'
import { useSession } from '../session'

const MIN_PASSWORD = 10 // comme dans user-service

export function SignIn() {
  const [creating, setCreating] = useState(false)
  const { signIn } = useSession()
  const navigate = useNavigate()
  const from = (useLocation().state as { from?: string } | null)?.from

  const logIn = useAction(api.logIn, {
    success: (user) => `Bonjour ${user.name}`,
    onSuccess: (user) => enter(user, from ?? '/'),
  })
  const register = useAction(api.register, {
    success: (user) => `Bienvenue ${user.name}`,
    onSuccess: (user) => enter(user, '/vehicules'), // il faut un véhicule pour réserver
  })
  const action = creating ? register : logIn

  function enter(user: User, path: string) {
    signIn(user)
    navigate(path, { replace: true })
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    const account = {
      email: String(form.get('email')).trim(),
      password: String(form.get('password')),
    }
    if (creating) register.mutate({ ...account, name: String(form.get('name')).trim() })
    else logIn.mutate(account)
  }

  return (
    <>
      <header className="page-head">
        <h1>{creating ? 'Créer un compte' : 'Se connecter'}</h1>
      </header>
      <form className="panel" onSubmit={submit}>
        {creating && (
          <label>
            Nom
            <input name="name" required maxLength={100} pattern=".*\S.*" autoComplete="name" />
          </label>
        )}
        <label>
          Email
          <input name="email" type="email" required maxLength={200} autoComplete="username" />
        </label>
        <label>
          Mot de passe
          <input
            // Un autre champ pour un nouveau mot de passe : le navigateur propose d'en créer un
            key={creating ? 'new' : 'current'}
            name="password"
            type="password"
            required
            minLength={creating ? MIN_PASSWORD : undefined}
            maxLength={200}
            autoComplete={creating ? 'new-password' : 'current-password'}
            aria-describedby={creating ? 'password-hint' : undefined}
          />
        </label>
        {creating && (
          <p id="password-hint" className="muted">
            Au moins {MIN_PASSWORD} caractères. Quelques mots sans rapport entre eux conviennent bien.
          </p>
        )}
        {action.error && <ErrorNotice error={action.error} />}
        <button className="button button-wide" disabled={action.isPending}>
          {register.isPending ? 'Vérification…' : creating ? 'Créer mon compte' : 'Se connecter'}
        </button>
        <button
          type="button"
          className="button button-quiet button-wide"
          onClick={() => {
            action.reset()
            setCreating(!creating)
          }}
        >
          {creating ? "J'ai déjà un compte" : 'Créer un compte'}
        </button>
      </form>
      <InstallApp />
    </>
  )
}
