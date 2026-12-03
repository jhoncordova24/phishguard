import type { ReactElement } from 'react'
import { ResponsiveContainer } from 'recharts'
import { COLORS } from '../format'

export const axisProps = { stroke: COLORS.grid, tick: { fill: COLORS.muted, fontSize: 12 }, tickLine: false }
export const tooltipProps = {
  contentStyle: { background: '#0a0f1a', border: '1px solid #26334a', borderRadius: 8, fontSize: 12 },
  labelStyle: { color: '#efefef' },
  itemStyle: { color: '#cbd5e1' },
  cursor: { fill: 'rgba(255,255,255,0.05)', stroke: '#475569' },
}
export const legendProps = {
  wrapperStyle: { fontSize: 12 },
  formatter: (v: string) => <span style={{ color: '#cbd5e1' }}>{v}</span>,
}

export function ChartCard({ title, note, empty, height = 280, className = '', children }: {
  title: string; note?: string; empty?: string | false; height?: number; className?: string
  children: ReactElement
}) {
  return (
    <section className={`card ${className}`}>
      <h2 className="text-sm font-semibold text-white">{title}</h2>
      {note && <p className="text-xs text-slate-400">{note}</p>}
      <div className="mt-3" style={{ height }}>
        {empty
          ? <div className="flex h-full items-center justify-center rounded-lg border border-dashed border-white/10 text-sm text-slate-400">{empty}</div>
          : <ResponsiveContainer width="100%" height="100%">{children}</ResponsiveContainer>}
      </div>
    </section>
  )
}
