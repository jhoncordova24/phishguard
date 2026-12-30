import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { api, session, setUnauthorizedHandler, type Session } from './api'
import type { TokenOut } from './types'

interface Auth {
  user: Session | null
  isAdmin: boolean
  /** La sesión se cerró porque el token venció, no porque el usuario saliera. */
  expired: boolean
  login: (username: string, password: string) => Promise<void>
  logout: () => void
}

const AuthContext = createContext<Auth>(null!)
export const useAuth = () => useContext(AuthContext)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState(session.get)

  const [expired, setExpired] = useState(false)

  const logout = useCallback(() => { session.clear(); setUser(null); setExpired(false) }, [])
  useEffect(() => setUnauthorizedHandler(() => { logout(); setExpired(true) }), [logout])

  const login = useCallback(async (username: string, password: string) => {
    const { access_token, role, full_name } = await api<TokenOut>('/auth/login', 'POST', { username, password })
    const s = { access_token, role, full_name }
    session.set(s)
    setUser(s)
    setExpired(false)
  }, [])

  // El rol solo adapta la interfaz; la API vuelve a validarlo en cada petición.
  const value = useMemo(() => ({ user, isAdmin: user?.role === 'admin_dti', expired, login, logout }), [user, expired, login, logout])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
