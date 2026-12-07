import { ChevronLeft, ChevronRight, Download, FileText, ImageOff, X } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import api from '../lib/api'
import { useFetch } from '../lib/hooks'
import { t } from '../lib/i18n'
import { Spinner } from './ui'

const isImage = (m) => m.content_type?.startsWith('image/')
const PARALLEL = 4

/** Fetch an authenticated file as an object URL (plain <img src> cannot send the auth header). */
async function blobUrl(url) {
  const r = await api.get(url, { responseType: 'blob' })
  return URL.createObjectURL(r.data)
}

/**
 * Load grid previews: a small server-made thumbnail for photos (falls back to the full file when
 * there is none, e.g. HEIC), nothing for other files. A few load at a time instead of one by one.
 */
export function useMediaUrls(media) {
  const [urls, setUrls] = useState({})
  useEffect(() => {
    let alive = true
    const created = []
    const queue = [...(media || [])]
    setUrls({})
    const worker = async () => {
      while (alive && queue.length) {
        const m = queue.shift()
        let u = null
        if (isImage(m)) {
          try {
            u = await blobUrl(`/media/${m.id}/thumb`)
          } catch {
            try { u = await blobUrl(`/media/${m.id}/file`) } catch { u = null }
          }
        } else {
          u = '' // not previewed; opened on demand
        }
        if (u) created.push(u)
        if (alive) setUrls((p) => ({ ...p, [m.id]: u }))
      }
    }
    Promise.all(Array.from({ length: PARALLEL }, worker))
    return () => { alive = false; created.forEach(URL.revokeObjectURL) }
  }, [media])
  return urls
}

/** Full-screen photo viewer with previous/next, download and close (Esc, arrow keys). */
function Lightbox({ items, index, onIndex, onClose }) {
  const m = items[index]
  const [url, setUrl] = useState(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    let alive = true
    let created = null
    setUrl(null)
    setFailed(false)
    blobUrl(`/media/${m.id}/file`).then((u) => { created = u; if (alive) setUrl(u) }).catch(() => alive && setFailed(true))
    return () => { alive = false; if (created) URL.revokeObjectURL(created) }
  }, [m.id])

  const go = useCallback((d) => onIndex((index + d + items.length) % items.length), [index, items.length, onIndex])
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === 'Escape') onClose()
      else if (e.key === 'ArrowRight' && items.length > 1) go(1)
      else if (e.key === 'ArrowLeft' && items.length > 1) go(-1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [go, onClose, items.length])

  return (
    <div role="dialog" aria-modal="true" aria-label={t('Photo viewer')} className="fixed inset-0 z-[120] flex flex-col bg-black/90" onClick={onClose}>
      <div className="flex items-center justify-between gap-3 px-4 py-3 text-sm text-white" onClick={(e) => e.stopPropagation()}>
        <span className="min-w-0 truncate">{m.caption || m.original_name || ''}{items.length > 1 ? ` · ${index + 1} / ${items.length}` : ''}</span>
        <span className="flex shrink-0 gap-1">
          {url && (
            <a href={url} download={m.original_name || `photo-${m.id}`} className="rounded-lg p-2 hover:bg-white/15" title={t('Download')} aria-label={t('Download')}>
              <Download className="h-5 w-5" />
            </a>
          )}
          <button type="button" onClick={onClose} className="rounded-lg p-2 hover:bg-white/15" title={t('Close')} aria-label={t('Close')}>
            <X className="h-5 w-5" />
          </button>
        </span>
      </div>
      <div className="relative flex min-h-0 flex-1 items-center justify-center px-2 pb-4">
        {failed ? (
          <div className="flex flex-col items-center gap-2 text-sm text-white/80"><ImageOff className="h-8 w-8" /> {t('File not available')}</div>
        ) : url ? (
          <img src={url} alt={m.caption || m.original_name || ''} className="max-h-full max-w-full object-contain" onClick={(e) => e.stopPropagation()} />
        ) : (
          <Spinner />
        )}
        {items.length > 1 && (
          <>
            <button type="button" onClick={(e) => { e.stopPropagation(); go(-1) }} aria-label={t('Previous')}
              className="absolute left-2 top-1/2 -translate-y-1/2 rounded-full bg-white/15 p-2 text-white hover:bg-white/25 sm:left-4">
              <ChevronLeft className="h-6 w-6" />
            </button>
            <button type="button" onClick={(e) => { e.stopPropagation(); go(1) }} aria-label={t('Next')}
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded-full bg-white/15 p-2 text-white hover:bg-white/25 sm:right-4">
              <ChevronRight className="h-6 w-6" />
            </button>
          </>
        )}
      </div>
    </div>
  )
}

/** Open a non-photo file (PDF, video) in a new tab. */
async function openFile(m) {
  const win = window.open('', '_blank')
  try {
    const u = await blobUrl(`/media/${m.id}/file`)
    if (win) win.location.href = u
    else window.location.href = u
    setTimeout(() => URL.revokeObjectURL(u), 60000)
  } catch {
    win?.close()
    alert(t('File not available'))
  }
}

/** Thumbnails of the given media records; click a photo to view it full size. `meta(m)` adds a line under each. */
export function MediaGrid({ media, empty, meta }) {
  const urls = useMediaUrls(media)
  const [viewing, setViewing] = useState(null)
  if (!media?.length) return empty ? <p className="text-sm text-gray-500">{empty}</p> : null
  const photos = media.filter(isImage)
  return (
    <>
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {media.map((m) => {
          const url = urls[m.id]
          return (
            <figure key={m.id} className="overflow-hidden rounded-lg border border-black/10">
              {isImage(m) ? (
                url === undefined ? (
                  <div className="flex h-32 items-center justify-center bg-gray-50"><Spinner /></div>
                ) : url === null ? (
                  <div className="flex h-32 flex-col items-center justify-center gap-1 bg-gray-50 px-2 text-center text-xs text-gray-500">
                    <ImageOff className="h-5 w-5" /> {t('File not available')}
                  </div>
                ) : (
                  <button type="button" className="block w-full" onClick={() => setViewing(photos.findIndex((p) => p.id === m.id))} aria-label={t('View photo')}>
                    <img src={url} alt={m.caption || m.original_name || ''} loading="lazy" className="h-32 w-full object-cover" />
                  </button>
                )
              ) : (
                <button type="button" onClick={() => openFile(m)} className="flex h-32 w-full items-center justify-center gap-1.5 bg-gray-50 px-2 text-xs text-brand-700 hover:underline">
                  <FileText className="h-5 w-5 shrink-0" /> <span className="truncate">{m.original_name || m.content_type}</span>
                </button>
              )}
              {(m.caption || m.location) && (
                <figcaption className="truncate px-2 py-1 text-[11px] text-gray-500">
                  {m.caption || `${m.location.lat.toFixed(4)}, ${m.location.lng.toFixed(4)}`}
                </figcaption>
              )}
              {meta && <div className="border-t border-black/5 px-2 py-1 text-[11px] leading-snug text-gray-600">{meta(m)}</div>}
            </figure>
          )
        })}
      </div>
      {viewing !== null && photos[viewing] && (
        <Lightbox items={photos} index={viewing} onIndex={setViewing} onClose={() => setViewing(null)} />
      )}
    </>
  )
}

/** Photos attached to one record (home visit, case, …), fetched by the component itself. */
export default function MediaGallery({ entityType, entityId, refreshKey, empty = t('No photos attached.') }) {
  const { data, loading } = useFetch(entityId ? '/media' : null, { entity_type: entityType, entity_id: entityId, _r: refreshKey })
  if (loading && !data) return <Spinner />
  return <MediaGrid media={data} empty={empty} />
}
