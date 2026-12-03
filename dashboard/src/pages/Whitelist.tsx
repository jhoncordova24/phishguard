import { Lock, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { api } from '../api'
import { useAuth } from '../auth'
import { ErrorBox, Loading } from '../components/ui'
import { dateTime } from '../format'
import { useApi } from '../hooks'
import type { WhitelistItem } from '../types'

export default function Whitelist() {
  const { isAdmin } = useAuth()
  const { data, error, reload } = useApi<WhitelistItem[]>('/whitelist')
  const [domain, setDomain] = useState('')
  const [description, setDescription] = useState('')
  const [actionError, setActionError] = useState('')

  const run = async (task: () => Promise<unknown>) => {
    setActionError('')
    try { await task(); reload() } catch (e) { setActionError((e as Error).message) }
  }

  const add = (e: FormEvent) => {
    e.preventDefault()
    run(async () => {
      await api('/whitelist', 'POST', { domain, description: description.trim() })
      setDomain('')
      setDescription('')
    })
  }

  const remove = (w: WhitelistItem) => {
    if (confirm(`¿Eliminar "${w.domain}" de la lista blanca? Volverá a evaluarse con el modelo.`))
      run(() => api(`/whitelist/${w.id}`, 'DELETE'))
  }

  return (
    <>
      <ErrorBox message={actionError || error} />
      {isAdmin ? (
        <form onSubmit={add} className="card mb-4 flex flex-wrap gap-2">
          <input className="input" aria-label="Dominio" placeholder="dominio.com.pe" value={domain} onChange={(e) => setDomain(e.target.value)} required />
          <input className="input min-w-64 flex-1" aria-label="Descripción" placeholder="Descripción" maxLength={256} value={description} onChange={(e) => setDescription(e.target.value)} />
          <button className="btn btn-primary"><Plus size={16} /> Agregar dominio</button>
          <p className="w-full text-xs text-slate-400">Se autoriza el dominio y todos sus subdominios, sin pasar por el modelo.</p>
        </form>
      ) : (
        <p className="mb-3 flex items-center gap-1 text-xs text-amber-300"><Lock size={14} /> Solo lectura (auditor)</p>
      )}
      {!data ? !error && <Loading /> : (
        <section className="card overflow-x-auto">
          <table className="w-full">
            <thead><tr>{['Dominio', 'Descripción', 'Agregado por', 'Fecha', ''].map((h, i) => <th key={i} className="th">{h}</th>)}</tr></thead>
            <tbody>
              {data.map((w) => (
                <tr key={w.id}>
                  <td className="td font-mono">{w.domain}</td>
                  <td className="td">{w.description}</td>
                  <td className="td">{w.added_by}</td>
                  <td className="td whitespace-nowrap">{dateTime(w.created_at)}</td>
                  <td className="td text-right">
                    {isAdmin && <button className="btn !py-1 text-red-300" onClick={() => remove(w)}><Trash2 size={14} /> Eliminar</button>}
                  </td>
                </tr>
              ))}
              {!data.length && <tr><td className="td text-center text-slate-400" colSpan={5}>La lista está vacía.</td></tr>}
            </tbody>
          </table>
        </section>
      )}
    </>
  )
}
