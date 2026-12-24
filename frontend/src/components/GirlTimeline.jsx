import { CalendarCheck, HeartPulse, Home, Tent } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { fmtDate, fmtNum, humanize } from '../lib/format'
import { bilingual, t } from '../lib/i18n'
import { Badge, Card, Empty, Spinner, cx } from './ui'

const KINDS = [
  { value: 'events', label: 'Events attended', icon: CalendarCheck },
  { value: 'camps', label: 'Camps attended', icon: Tent },
  { value: 'home_visits', label: 'Home visits', icon: Home },
  { value: 'health_checks', label: 'Health check-ups', icon: HeartPulse },
]

function kindOf(item) {
  if (item.type === 'event') return item.is_camp ? 'camps' : 'events'
  return item.type === 'health_check' ? 'health_checks' : 'home_visits'
}

function describe(item) {
  if (item.type === 'event') {
    const type = bilingual(item.event_type_label, item.event_type_label_mr) || humanize(item.event_type)
    return { title: item.title || type, sub: item.title && item.title !== type ? type : null }
  }
  if (item.type === 'health_check') return { title: t('Health check-up'), sub: item.hb_level ? `Hb ${item.hb_level}` : null }
  return { title: t('Home visit'), sub: item.purpose ? humanize(item.purpose) : t('From the daily report') }
}

function Status({ item }) {
  if (item.type === 'event') {
    if (item.event_status === 'cancelled') return <Badge>{t('Cancelled')}</Badge>
    return item.present ? <Badge tone="green">{t('Present')}</Badge> : <Badge tone="red">{t('Absent')}</Badge>
  }
  return item.visit_status && item.visit_status !== 'completed' ? <Badge tone="yellow">{humanize(item.visit_status)}</Badge> : null
}

/** Everything one girl took part in, newest first. The tiles count what she attended and filter the list. */
export default function GirlTimeline({ data }) {
  const [only, setOnly] = useState(null)
  if (!data) return <Spinner />
  const items = data.items.filter((i) => !only || kindOf(i) === only)
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {KINDS.map((k) => (
          <button key={k.value} type="button" aria-pressed={only === k.value} onClick={() => setOnly(only === k.value ? null : k.value)}
            className={cx('rounded-lg border bg-white px-3 py-2 text-left', only === k.value ? 'border-brand-600 ring-2 ring-brand-100' : 'border-black/10 hover:border-brand-500')}>
            <span className="flex items-center gap-1.5 text-xs text-gray-500"><k.icon className="h-3.5 w-3.5" />{t(k.label)}</span>
            <span className="text-lg font-semibold text-gray-900">{fmtNum(data.counts?.[k.value] ?? 0)}</span>
          </button>
        ))}
      </div>
      <Card title={t('Timeline')} actions={only && <button type="button" className="text-xs font-medium text-brand-700 hover:underline" onClick={() => setOnly(null)}>{t('Show all')}</button>}>
        {!items.length ? <Empty>{t('Nothing recorded for this girl yet.')}</Empty> : (
          <ol className="ml-2 border-l border-gray-200">
            {items.map((i) => {
              const Icon = KINDS.find((k) => k.value === kindOf(i)).icon
              const { title, sub } = describe(i)
              const more = [sub, bilingual(i.village_name, i.village_name_mr), i.gat_names, i.volunteer_name].filter(Boolean)
              return (
                <li key={`${i.type}-${i.id}`} className="relative pb-4 pl-6 last:pb-0">
                  <span className="absolute -left-3 top-0 flex h-6 w-6 items-center justify-center rounded-full border border-gray-200 bg-white text-brand-700"><Icon className="h-3.5 w-3.5" /></span>
                  <div className="text-xs text-gray-500">{fmtDate(i.date)}</div>
                  <div className="flex flex-wrap items-center gap-2 text-sm font-medium text-gray-900">
                    {i.type === 'event' ? <Link className="hover:text-brand-700 hover:underline" to={`/events/${i.id}`}>{title}</Link> : title}
                    <Status item={i} />
                  </div>
                  {more.length > 0 && <div className="text-xs text-gray-600">{more.join(' · ')}</div>}
                  {i.observations && <p className="mt-0.5 text-sm text-gray-600">{i.observations}</p>}
                </li>
              )
            })}
          </ol>
        )}
      </Card>
    </div>
  )
}
