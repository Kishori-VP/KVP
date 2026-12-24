import { ChevronDown, ChevronRight } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { fmtDate, fmtNum } from '../lib/format'
import { t } from '../lib/i18n'
import { Badge, Card, cx } from './ui'

const NOT_IN_GAT = 'Not in any gat' // the backend's name for girls without a gat

function Counts({ node }) {
  const parts = [['gats_count', '{n} gats'], ['girls', '{n} girls'], ['boys', '{n} boys'], ['activity_count', '{n} activities and visits']]
    .filter(([k]) => node[k]).map(([k, label]) => t(label, { n: fmtNum(node[k]) }))
  return <span className="text-xs font-normal text-gray-500">{parts.join(' · ') || t('no members')}</span>
}

/** One level of the tree. Its content is only drawn once opened: a full report lists thousands of children. */
function Branch({ title, node, badge, strong, disabled, children }) {
  const [open, setOpen] = useState(false)
  const Icon = open ? ChevronDown : ChevronRight
  return (
    <li>
      <button type="button" disabled={disabled} aria-expanded={open} onClick={() => setOpen(!open)}
        className={cx('flex w-full flex-wrap items-center gap-x-2 gap-y-0.5 px-3 py-2 text-left text-sm hover:bg-brand-50/60 disabled:hover:bg-transparent', strong && 'font-semibold text-gray-900')}>
        <Icon className={cx('h-4 w-4 shrink-0 text-brand-700', disabled && 'invisible')} />
        <span>{title}</span>{badge}<Counts node={node} />
      </button>
      {open && <div className="ml-5 border-l border-gray-200 pl-1">{children()}</div>}
    </li>
  )
}

function ActivityList({ items }) {
  return (
    <ul className="space-y-1 py-1 pl-8 pr-3 text-sm text-gray-700">
      {items.map((a, i) => <li key={i}><span className="mr-2 whitespace-nowrap text-xs text-gray-500">{fmtDate(a.date)}</span>{t(a.text)}</li>)}
    </ul>
  )
}

function Member({ m }) {
  const counts = [m.events && t('{n} events attended', { n: m.events }), m.visits && t('{n} home visits done', { n: m.visits })].filter(Boolean)
  return (
    <li className="px-3 py-1.5 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        {m.girl_id ? <Link className="font-medium text-brand-700 hover:underline" to={`/girls/${m.girl_id}`}>{m.name}</Link> : <span className="font-medium text-gray-900">{m.name}</span>}
        <Badge tone={m.gender === 'boy' ? 'blue' : 'brand'}>{m.gender === 'boy' ? t('Boy') : t('Girl')}</Badge>
        <span className="text-xs text-gray-500">{counts.join(' · ') || t('No activity in this period')}</span>
      </div>
      {m.activities.length > 0 && <ActivityList items={m.activities} />}
    </li>
  )
}

/** Drill-down report: taluka → village → Kishori / Bal Panchayat gat → girls and boys → activities and visits. */
export default function ReportTree({ tree }) {
  return (
    <Card title={t('Taluka → village → gat → girls and boys')} padded={false}>
      <p className="px-3 pt-2 text-xs text-gray-500">{t('Click a row to open it.')}</p>
      <ul className="divide-y divide-gray-100 py-1">
        {tree.map((taluka) => (
          <Branch key={taluka.name} title={taluka.name} node={taluka} strong>{() => (
            <ul>{taluka.villages.map((v) => (
              <Branch key={v.name} title={v.name} node={v} strong disabled={!v.gats.length && !v.activities.length}>{() => (
                <ul>
                  {v.activities.length > 0 && (
                    <Branch title={t('Activities in the village')} node={{ activity_count: v.activity_count }}>{() => <ActivityList items={v.activities} />}</Branch>
                  )}
                  {v.gats.map((g, i) => (
                    <Branch key={`${g.name}-${i}`} title={g.name === NOT_IN_GAT ? t(g.name) : g.name} node={g} disabled={!g.members.length}
                      badge={g.type && <Badge tone={g.type === 'kishori' ? 'brand' : 'blue'}>{t(g.type_label)}</Badge>}>{() => (
                        <ul className="divide-y divide-gray-50">{g.members.map((m, j) => <Member key={m.girl_id || j} m={m} />)}</ul>
                      )}</Branch>
                  ))}
                </ul>
              )}</Branch>
            ))}</ul>
          )}</Branch>
        ))}
      </ul>
    </Card>
  )
}
