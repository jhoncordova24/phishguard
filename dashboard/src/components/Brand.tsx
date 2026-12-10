import { Moon, Sun } from 'lucide-react'
import { useTheme } from '../theme'

export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="shrink-0">
      <rect width="32" height="32" rx="7" className="fill-accent" />
      <path d="M16 6.5 24 9.4v6.2c0 4.9-3.3 8.400-8 10-4.700-1.600-8-5.100-8-10V9.4z" fill="none" strokeWidth="2.2" strokeLinejoin="round" className="stroke-on-accent" />
      <path d="m12.4 15.800 2.700 2.700 4.800-5" fill="none" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" className="stroke-on-accent" />
    </svg>
  )
}

export function ThemeToggle({ className = '' }: { className?: string }) {
  const [theme, toggle] = useTheme()
  const label = theme === 'dark' ? 'Cambiar a modo claro' : 'Cambiar a modo oscuro'
  return (
    <button type="button" className={`btn !p-2 ${className}`} onClick={toggle} aria-label={label} title={label}>
      {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
    </button>
  )
}
