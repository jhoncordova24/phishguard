import { Loader2, Lock, ShieldCheck } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Navigate } from 'react-router-dom'
import { useAuth } from '../auth'
import { ErrorBox } from '../components/ui'

export default function Login() {
  const { user, login } = useAuth()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  if (user) return <Navigate to="/" replace />

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const f = new FormData(e.currentTarget)
    setBusy(true)
    setError('')
    try {
      await login(String(f.get('username')).trim(), String(f.get('password')))
    } catch (err) {
      setError((err as Error).message)
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm !p-8">
        <div className="mb-6 text-center">
          <ShieldCheck size={44} className="mx-auto text-sky-400" />
          <h1 className="mt-2 text-2xl font-semibold text-white">PhishGuard</h1>
          <p className="text-sm text-slate-400">Centro de Operaciones · DTI e investigación</p>
        </div>
        <ErrorBox message={error} />
        <label className="mb-3 block text-sm text-slate-300">
          Usuario
          <input name="username" className="input mt-1 w-full" autoComplete="username" maxLength={64} required autoFocus />
        </label>
        <label className="mb-6 block text-sm text-slate-300">
          Contraseña
          <input name="password" type="password" className="input mt-1 w-full" autoComplete="current-password" maxLength={72} required />
        </label>
        <button className="btn btn-primary w-full" disabled={busy}>
          {busy ? <Loader2 size={16} className="animate-spin" /> : <Lock size={16} />} Iniciar sesión
        </button>
      </form>
    </main>
  )
}
