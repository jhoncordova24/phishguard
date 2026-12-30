import { Eye, EyeOff, Loader2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Navigate } from 'react-router-dom'
import photo from '../assets/login.jpg'
import { useAuth } from '../auth'
import { Logo, ThemeToggle } from '../components/Brand'
import { ErrorBox } from '../components/ui'

export default function Login() {
  const { user, expired, login } = useAuth()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [visible, setVisible] = useState(false)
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
    <main className="grid min-h-screen bg-surface lg:grid-cols-2">
      <section className="relative hidden overflow-hidden bg-[#0f1215] lg:block">
        <img src={photo} alt="" className="absolute inset-0 size-full object-cover" />
        <div className="absolute inset-0 bg-linear-to-t from-black/90 via-black/30 to-black/40" />
        <div className="relative flex h-full flex-col justify-end p-12 text-white xl:p-16">
          <h2 className="max-w-md text-4xl leading-[1.15] font-semibold">Cada enlace se revisa antes de abrirse.</h2>
          <p className="mt-4 max-w-md text-white/75">
            Protección contra phishing para las estaciones de trabajo.
          </p>
        </div>
      </section>

      <section className="flex flex-col p-6 sm:p-10">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <Logo />
            <span className="font-display text-lg font-semibold">PhishGuard</span>
          </div>
          <ThemeToggle />
        </div>

        <form onSubmit={submit} className="m-auto w-full max-w-sm py-10">
          <h1 className="text-3xl font-semibold">Iniciar sesión</h1>
          <p className="mt-2 mb-8 text-sm text-muted">Ingrese con su cuenta del panel de seguridad.</p>
          {expired && !error && <p role="status" className="mb-4 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-sm text-warn">Su sesión venció. Vuelva a iniciar sesión.</p>}
          <ErrorBox message={error} />
          <label className="mb-4 block text-sm font-medium">
            Usuario
            <input name="username" className="input mt-1.5 w-full !py-2.5" autoComplete="username" maxLength={64} required autoFocus />
          </label>
          <label className="mb-7 block text-sm font-medium">
            Contraseña
            <span className="relative mt-1.5 block">
              <input name="password" type={visible ? 'text' : 'password'} className="input w-full !py-2.5 !pr-11" autoComplete="current-password" maxLength={72} required />
              <button type="button" className="absolute inset-y-0 right-0 flex w-11 cursor-pointer items-center justify-center text-muted hover:text-ink"
                onClick={() => setVisible((v) => !v)} aria-label={visible ? 'Ocultar contraseña' : 'Mostrar contraseña'}>
                {visible ? <EyeOff size={18} /> : <Eye size={18} />}
              </button>
            </span>
          </label>
          <button className="btn btn-primary w-full !py-2.5" disabled={busy}>
            {busy && <Loader2 size={16} className="animate-spin" />} Ingresar
          </button>
        </form>

        <p className="text-center text-xs text-muted">Acceso restringido a personal autorizado.</p>
      </section>
    </main>
  )
}
