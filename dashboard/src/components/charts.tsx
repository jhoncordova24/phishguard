import type { ReactElement } from 'react'
import { ResponsiveContainer } from 'recharts'
import { COLORS } from '../format'

export const axisProps = { stroke: COLORS.grid, tick: { fill: COLORS.muted, fontSize: 12 }, tickLine: false }
export const tooltipProps = {
  contentStyle: { background: 'var(--surface)', border: '1px solid var(--line)', borderRadius: 8, fontSize: 12 },
  labelStyle: { color: 'var(--ink)' },
  itemStyle: { color: 'var(--ink)' },
  cursor: { fill: 'var(--subtle)', stroke: 'var(--muted)' },
}
export const legendProps = {
  wrapperStyle: { fontSize: 12 },
  formatter: (v: string) => <span style={{ color: 'var(--ink)' }}>{v}</span>,
}

export function ChartCard({ title, note, empty, height = 280, className = '', children }: {
  title: string; note?: string; empty?: string | false; height?: number; className?: string
  children: ReactElement
}) {
  return (
    <section className={`card ${className}`}>
      <h2 className="text-base font-semibold">{title}</h2>
      {note && <p className="text-xs text-muted">{note}</p>}
      <div className="mt-3" style={{ height }}>
        {empty
          ? <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-line text-sm text-muted">{empty}</div>
          : <ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer>}
      </div>
    </section>
  )
}
