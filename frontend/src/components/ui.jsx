import { AlertCircle, ChevronLeft, ChevronRight, Loader2, X } from 'lucide-react'
import { useEffect } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../lib/auth'
import { humanize } from '../lib/format'
import { locale, t } from '../lib/i18n'

export function cx(...classes) {
  return classes.filter(Boolean).join(' ')
}

const BTN = {
  primary: 'bg-brand-gradient bg-brand-gradient-hover text-white',
  secondary: 'border border-gray-200 bg-white text-gray-800 shadow-sm hover:border-brand-200 hover:bg-brand-50 disabled:text-gray-400',
  danger: 'bg-red-600 text-white hover:bg-red-700 disabled:bg-red-300',
  ghost: 'text-brand-700 hover:bg-brand-50 disabled:text-gray-400',
  light: 'bg-white text-brand-800 shadow hover:bg-brand-50',
}

export function Button({ variant = 'primary', size = 'md', busy, className, children, icon: Icon, ...props }) {
  return (
    <button
      type="button"
      className={cx(
        'inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-all focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 disabled:cursor-not-allowed',
        size === 'sm' ? 'px-2.5 py-1.5 text-xs' : 'px-3.5 py-2 text-sm',
        BTN[variant],
        className,
      )}
      disabled={busy || props.disabled}
      {...props}
    >
      {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : Icon ? <Icon className="h-4 w-4" /> : null}
      {children}
    </button>
  )
}

export function Card({ title, actions, children, className, padded = true }) {
  return (
    <section className={cx('overflow-hidden rounded-2xl border border-gray-200/80 bg-white shadow-sm shadow-slate-900/[0.03]', className)}>
      {(title || actions) && (
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-gray-100 bg-gradient-to-r from-brand-50/60 to-white px-4 py-3">
          {title && <h2 className="text-sm font-semibold tracking-[-0.01em] text-gray-900">{title}</h2>}
          {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
        </header>
      )}
      <div className={padded ? 'p-4' : ''}>{children}</div>
    </section>
  )
}

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-5 sm:mb-6 flex flex-col sm:flex-row sm:flex-wrap sm:items-end justify-between gap-3">
      <div className="min-w-0 sm:flex-1 sm:basis-64">
        <h1 className="text-xl sm:text-2xl font-semibold tracking-tight text-gray-900">{title}</h1>
        {subtitle && <p className="mt-1 text-xs sm:text-sm leading-relaxed text-gray-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2 shrink-0 max-w-full [&>button]:flex-1 [&>button]:whitespace-nowrap sm:[&>button]:flex-none [&>div]:flex-1 sm:[&>div]:flex-none">{actions}</div>}
    </div>
  )
}

const TONES = {
  gray: 'bg-gray-100 text-gray-700',
  brand: 'bg-brand-100 text-brand-800',
  green: 'bg-green-100 text-green-800',
  yellow: 'bg-amber-100 text-amber-800',
  orange: 'bg-orange-100 text-orange-800',
  red: 'bg-red-100 text-red-800',
  blue: 'bg-blue-100 text-blue-800',
}

const STATUS_TONE = {
  active: 'green', approved: 'green', completed: 'green', achieved: 'green', on_track: 'green', synced: 'green',
  verified: 'green', resolved: 'green', normal: 'green', sent: 'green', logged: 'green', closed: 'gray',
  upcoming: 'blue', scheduled: 'blue', planned: 'blue', today: 'brand', ongoing: 'brand', open: 'blue', in_progress: 'brand',
  pending: 'yellow', at_risk: 'yellow', delayed: 'yellow', mild: 'yellow', medium: 'yellow', skipped: 'gray',
  overdue: 'orange', escalated: 'orange', high: 'orange', moderate: 'orange', inactive: 'gray', cancelled: 'gray',
  missed: 'red', rejected: 'red', critical: 'red', severe: 'red', failed: 'red', no_recent_activity: 'red', low: 'gray',
}

export function Badge({ tone, children }) {
  return <span className={cx('inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium', TONES[tone || 'gray'])}>{children}</span>
}

/** Badge whose colour follows a status code; always shows the text label (never colour alone). */
export function StatusBadge({ value }) {
  if (value === null || value === undefined) return <span className="text-gray-400">—</span>
  return <Badge tone={STATUS_TONE[value] || 'gray'}>{t(humanize(value))}</Badge>
}

/**
 * Labelled form control. Use `group` when wrapping several controls (checkbox lists,
 * chips, key/value rows): it renders a fieldset instead of a <label>, because nested
 * labels are invalid HTML and make clicks toggle the wrong control.
 */
export function Field({ label, hint, error, children, className, group }) {
  const below = error
    ? <span role="alert" className="mt-1 block text-xs text-red-700">{error}</span>
    : hint && <span className="mt-1 block text-xs text-gray-500">{hint}</span>
  if (group) {
    return (
      <fieldset className={cx('block', className)}>
        {label && <legend className="mb-1 block text-xs font-medium text-gray-700">{label}</legend>}
        {children}
        {below}
      </fieldset>
    )
  }
  return (
    <label className={cx('block', className)}>
      {label && <span className="mb-1 block text-xs font-medium text-gray-700">{label}</span>}
      {children}
      {below}
    </label>
  )
}

const INPUT = 'w-full rounded-lg border border-gray-200 bg-white px-3 py-2.5 sm:py-2 text-base sm:text-sm shadow-sm outline-none transition placeholder:text-gray-400 focus:border-brand-500 focus:ring-2 focus:ring-brand-100 disabled:bg-gray-50'

export function Input({ className, ...props }) {
  return <input className={cx(INPUT, className)} {...props} />
}

export function Textarea({ className, ...props }) {
  return <textarea className={cx(INPUT, className)} rows={3} {...props} />
}

/** options: [{value, label}] or strings */
export function Select({ options = [], placeholder, ...props }) {
  return (
    <select className={INPUT} {...props}>
      {placeholder !== undefined && <option value="">{typeof placeholder === 'string' ? t(placeholder) : placeholder}</option>}
      {options.map((o) => {
        const opt = typeof o === 'string' ? { value: o, label: humanize(o) } : o
        return (
          <option key={opt.value} value={opt.value}>
            {typeof opt.label === 'string' ? t(opt.label) : opt.label}
          </option>
        )
      })}
    </select>
  )
}

export function Checkbox({ label, ...props }) {
  return (
    <label className="inline-flex items-center gap-2 text-sm text-gray-700">
      <input type="checkbox" className="h-4 w-4 rounded border-gray-300 text-brand-600" {...props} />
      {label}
    </label>
  )
}

export function Spinner({ label = t('Loading…') }) {
  return (
    <div className="flex items-center gap-2 py-8 text-sm text-gray-500 justify-center">
      <Loader2 className="h-4 w-4 animate-spin" /> {label}
    </div>
  )
}

export function ErrorBox({ message }) {
  if (!message) return null
  return (
    <div className="mb-3 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">
      <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
      <span className="whitespace-pre-line">{message}</span>
    </div>
  )
}

export function Empty({ children = t('No records found.') }) {
  return <div className="py-8 text-center text-sm text-gray-500">{children}</div>
}

const isBlank = (v) => v === null || v === undefined || v === '' || v === '—'

/**
 * Click handlers for a row that opens a page: a plain click goes there, Ctrl/Cmd/Shift-click
 * or a middle click opens it in a new tab. Clicks on a link or button inside the row are left alone.
 */
function rowLinkHandlers(href, navigate) {
  const inner = (e) => e.target.closest?.('a, button, input, select, textarea, label')
  return {
    onClick: (e) => {
      if (inner(e)) return
      if (e.ctrlKey || e.metaKey || e.shiftKey) window.open(href, '_blank', 'noopener')
      else navigate(href)
    },
    onAuxClick: (e) => {
      if (e.button === 1 && !inner(e)) { e.preventDefault(); window.open(href, '_blank', 'noopener') }
    },
    onKeyDown: (e) => { if (e.key === 'Enter' && e.target === e.currentTarget) navigate(href) },
    tabIndex: 0,
    title: t('Ctrl+click to open in a new tab'),
  }
}

function rowProps(row, onRowClick, rowHref, navigate) {
  if (rowHref) return rowLinkHandlers(rowHref(row), navigate)
  return onRowClick ? { onClick: () => onRowClick(row) } : {}
}

/**
 * On phones, each row becomes a card: first column is the title, labelled columns
 * become label/value pairs, unlabelled columns (actions, flags) sit at the bottom.
 * Columns with `mobileHidden` are left out of the card.
 */
function StackedRows({ columns, rows, onRowClick, rowHref, rowKey }) {
  const navigate = useNavigate()
  const clickable = Boolean(onRowClick || rowHref)
  const [head, ...rest] = columns.filter((c) => !c.mobileHidden)
  const fields = rest.filter((c) => c.label)
  const extras = rest.filter((c) => !c.label)
  const cell = (c, row) => (c.render ? c.render(row) : row[c.key])
  return (
    <ul className="divide-y divide-gray-100">
      {rows.map((row, i) => {
        const shown = fields.map((c) => [c, cell(c, row)]).filter(([, v]) => !isBlank(v))
        const bottom = extras.map((c) => [c, cell(c, row)]).filter(([, v]) => !isBlank(v))
        return (
          <li
            key={rowKey(row) ?? i}
            {...rowProps(row, onRowClick, rowHref, navigate)}
            className={cx('px-3.5 py-3', clickable && 'cursor-pointer active:bg-brand-50/60')}
          >
            {head && <div className="text-sm font-semibold text-gray-900 break-words">{isBlank(cell(head, row)) ? '—' : cell(head, row)}</div>}
            {shown.length > 0 && (
              <dl className="mt-1.5 grid grid-cols-2 gap-x-3 gap-y-1.5 text-sm">
                {shown.map(([c, v]) => (
                  <div key={c.key} className="min-w-0">
                    <dt className="text-[11px] font-medium uppercase tracking-wide text-gray-400">{c.label}</dt>
                    <dd className="break-words text-gray-800">{v}</dd>
                  </div>
                ))}
              </dl>
            )}
            {bottom.length > 0 && (
              <div className="mt-2 flex flex-wrap items-center gap-2" onClick={(e) => e.stopPropagation()}>
                {bottom.map(([c, v]) => <div key={c.key}>{v}</div>)}
              </div>
            )}
          </li>
        )
      })}
    </ul>
  )
}

/**
 * columns: [{key, label, render?(row), className?, mobileHidden?}]
 * Volunteers get stacked cards on phones (they work from mobile in the field).
 * rowHref(row): the page a row opens; unlike onRowClick it also opens in a new tab on Ctrl/middle click.
 */
export function Table({ columns, rows, onRowClick, rowHref, empty, rowKey = (r) => r.id, stacked }) {
  const { user } = useAuth() || {}
  const navigate = useNavigate()
  const clickable = Boolean(onRowClick || rowHref)
  if (!rows?.length) return <Empty>{empty}</Empty>
  const useCards = stacked ?? user?.role === 'volunteer'
  const table = (
    // No touch-action override here: `pan-x` alone stopped phones from scrolling the page vertically
    // when a swipe started on a (clickable) row, which left no room on the sides to scroll long lists.
    <div className={cx('overflow-x-auto', useCards && 'hidden sm:block')} style={{ WebkitOverflowScrolling: 'touch' }}>
      <table className="min-w-full text-sm">
        <thead>
          <tr className="border-b border-gray-200 text-left text-xs uppercase tracking-wide text-gray-500">
            {columns.map((c) => (
              <th key={c.key} className={cx('px-3 py-2.5 font-medium whitespace-nowrap', c.className)}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr
              key={rowKey(row) ?? i}
              {...rowProps(row, onRowClick, rowHref, navigate)}
              className={cx('border-b border-gray-100 last:border-0 transition-colors', clickable && 'cursor-pointer hover:bg-brand-50/60 active:bg-brand-100/40 focus-visible:outline-2 focus-visible:outline-brand-600')}
            >
              {columns.map((c) => (
                <td key={c.key} className={cx('px-3 py-2.5 align-top', c.className)}>
                  {c.render ? c.render(row) : (row[c.key] ?? '—')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
  if (!useCards) return table
  return (
    <>
      <div className="sm:hidden">
        <StackedRows columns={columns} rows={rows} onRowClick={onRowClick} rowHref={rowHref} rowKey={rowKey} />
      </div>
      {table}
    </>
  )
}

export function Pagination({ page, pageSize, total, onPage }) {
  const pages = Math.max(1, Math.ceil((total || 0) / pageSize))
  // A page number kept in the address bar can outlive the list shrinking (records removed, filter
  // changed elsewhere): move back to the last page that exists instead of showing an empty list.
  const beyond = total != null && page > pages
  useEffect(() => { if (beyond) onPage(pages) }, [beyond, pages, onPage])
  if (!total || total <= pageSize) return null
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-gray-100 px-3 py-2 text-sm text-gray-600">
      <span className="tabular text-xs sm:text-sm">
        {(page - 1) * pageSize + 1}–{Math.min(page * pageSize, total)} {t('of')} {total.toLocaleString(locale())}
      </span>
      <div className="flex gap-1">
        <Button variant="secondary" size="sm" icon={ChevronLeft} disabled={page <= 1} onClick={() => onPage(page - 1)}>
          {t('Prev')}
        </Button>
        <Button variant="secondary" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          {t('Next')} <ChevronRight className="h-4 w-4" />
        </Button>
      </div>
    </div>
  )
}

export function Modal({ open, title, onClose, children, footer, wide }) {
  useEffect(() => {
    if (!open) return
    const onKey = (e) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/50 sm:p-6 backdrop-blur-xs" onMouseDown={onClose}>
      <div
        className={cx(
          'w-full max-h-[92dvh] sm:max-h-[calc(100vh-3rem)] flex flex-col rounded-t-2xl sm:rounded-2xl bg-white shadow-2xl transition-all pb-[env(safe-area-inset-bottom)] sm:pb-0',
          wide === 'xl' ? 'max-w-5xl' : wide ? 'max-w-3xl' : 'max-w-lg',
        )}
        onMouseDown={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
      >
        <div className="flex shrink-0 items-center justify-between border-b border-gray-100 px-4 py-3 sm:px-5 sm:py-3.5">
          <h3 className="font-semibold text-gray-900 text-sm sm:text-base">{title}</h3>
          <button type="button" onClick={onClose} className="rounded-lg p-1.5 text-gray-400 hover:bg-gray-100 hover:text-gray-600 active:scale-95 transition" aria-label={t('Close')}>
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="space-y-3.5 overflow-y-auto px-4 py-3.5 sm:px-5 sm:py-4 flex-1">{children}</div>
        {footer && <div className="flex shrink-0 flex-wrap justify-end gap-2 border-t border-gray-100 px-4 py-3 sm:px-5 [&>button]:flex-1 sm:[&>button]:flex-none">{footer}</div>}
      </div>
    </div>
  )
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="mb-4 flex gap-1 overflow-x-auto border-b border-gray-200 [scrollbar-width:none]">
      {tabs.map((tabItem) => {
        const v = typeof tabItem === 'string' ? tabItem : tabItem.value
        const rawLabel = typeof tabItem === 'string' ? humanize(tabItem) : tabItem.label
        const label = typeof rawLabel === 'string' ? t(rawLabel) : rawLabel
        return (
          <button
            key={v}
            type="button"
            onClick={() => onChange(v)}
            className={cx(
              '-mb-px shrink-0 whitespace-nowrap border-b-2 px-3 py-2.5 sm:py-2 text-sm font-medium',
              value === v ? 'border-brand-600 text-brand-700' : 'border-transparent text-gray-500 hover:text-gray-800',
            )}
          >
            {label}
          </button>
        )
      })}
    </div>
  )
}

/** KPI tile: label, big number, optional sub line. */
export function StatTile({ label, value, sub, tone }) {
  return (
    <div className="relative overflow-hidden rounded-xl border border-gray-200/80 bg-white px-4 py-3.5 shadow-sm shadow-slate-900/[0.03] transition-all hover:-translate-y-0.5 hover:shadow-md before:absolute before:inset-x-0 before:top-0 before:h-1 before:bg-brand-gradient">
      <div className="text-xs font-medium text-gray-500">{label}</div>
      <div className={cx('mt-1 text-2xl font-semibold tracking-tight', tone === 'alert' ? 'text-red-700' : 'text-gray-900')}>
        {value ?? '—'}
      </div>
      {sub && <div className="mt-0.5 text-xs text-gray-500">{sub}</div>}
    </div>
  )
}

export function DefinitionList({ items }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
      {items.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-3 border-b border-gray-100 py-1.5">
          <dt className="text-gray-500">{t(k)}</dt>
          <dd className="text-right font-medium text-gray-900">{v ?? '—'}</dd>
        </div>
      ))}
    </dl>
  )
}

export function ProgressBar({ pct, status }) {
  const width = Math.max(0, Math.min(100, pct || 0))
  const color = { achieved: 'bg-good', on_track: 'bg-good', at_risk: 'bg-warning', missed: 'bg-critical' }[status] || 'bg-brand-500'
  return (
    <div className="flex items-center gap-2">
      <div className="h-2 w-full min-w-16 overflow-hidden rounded-full bg-gray-100">
        <div className={cx('h-full rounded-full', color)} style={{ width: `${width}%` }} />
      </div>
      <span className="tabular w-12 text-right text-xs text-gray-600">{pct ?? 0}%</span>
    </div>
  )
}
