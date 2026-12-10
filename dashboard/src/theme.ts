import { useEffect, useState } from 'react'

export type Theme = 'light' | 'dark'

// El tema inicial lo fija un script en index.html, antes de pintar, para evitar parpadeos.
export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => (document.documentElement.dataset.theme as Theme) || 'light')
  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem('phishguard.theme', theme)
  }, [theme])
  return [theme, () => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))] as const
}
