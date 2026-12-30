import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import api, { clean, errorMessage } from './api'
import { getLang } from './i18n'

const SEARCH_DELAY = 300 // ms without a keystroke before a search is sent

/** True when the search text (`q`) is what changed; typing also sends the list back to page 1. */
function isTyping(before, after) {
  const split = (key) => {
    const { q = '', page: _page, ...rest } = JSON.parse(key)
    return [q, JSON.stringify(rest)]
  }
  const [q1, rest1] = split(before)
  const [q2, rest2] = split(after)
  return q1 !== q2 && rest1 === rest2
}

/**
 * GET a resource and re-fetch when the url or params change. Typing in a search box (the `q`
 * param) waits for a short pause, so a word sends one request instead of one per letter.
 * Returns { data, error, loading, reload, setData }.
 */
export function useFetch(url, params = null, { enabled = true } = {}) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [loading, setLoading] = useState(Boolean(url && enabled))
  const key = JSON.stringify(params || {})
  const seq = useRef(0)

  const load = useCallback(async () => {
    if (!url || !enabled) return
    const mine = ++seq.current
    setLoading(true)
    setError(null)
    try {
      const r = await api.get(url, { params: clean(JSON.parse(key)) })
      if (mine === seq.current) setData(r.data)
    } catch (e) {
      if (mine === seq.current) setError(errorMessage(e))
    } finally {
      if (mine === seq.current) setLoading(false)
    }
  }, [url, key, enabled])

  const lastKey = useRef(key)
  useEffect(() => {
    const typing = isTyping(lastKey.current, key)
    lastKey.current = key
    if (!typing) {
      load()
      return
    }
    seq.current++ // an answer still on its way is for the previous text
    const timer = setTimeout(load, SEARCH_DELAY)
    return () => clearTimeout(timer)
  }, [load, key])

  return { data, error, loading, reload: load, setData }
}

const isPlainObject = (v) => v !== null && typeof v === 'object' && !Array.isArray(v)
const same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null)
const decode = (raw, like) => {
  if (typeof like === 'string' || like === undefined || like === null) return raw
  try { return JSON.parse(raw) } catch { return like }
}
const encode = (v) => (typeof v === 'string' ? v : JSON.stringify(v))

/**
 * Like useState, but kept in the address bar so a list's page, filters and tab survive a refresh,
 * the back button and a shared link. An object keeps each field as its own query parameter
 * (?status=cancelled&village_id=…); anything else uses `name` (?page=2). Values equal to the
 * initial value are left out of the URL.
 */
export function useUrlState(name, initial) {
  const [params, setParams] = useSearchParams()
  const [init] = useState(initial)
  const read = useCallback((p) => {
    if (!isPlainObject(init)) {
      const raw = p.get(name)
      return raw === null ? init : decode(raw, init)
    }
    const out = { ...init }
    for (const k of Object.keys(init)) {
      const raw = p.get(k)
      if (raw !== null) out[k] = decode(raw, init[k])
    }
    return out
  }, [name, init])
  const keys = isPlainObject(init) ? Object.keys(init) : [name]
  const snapshot = JSON.stringify(keys.map((k) => params.get(k)))
  const value = useMemo(() => read(params), [snapshot, read]) // eslint-disable-line react-hooks/exhaustive-deps

  const set = useCallback((next) => {
    // Start from the live URL, not the last render, so two setters in one click both stick.
    const p = new URLSearchParams(window.location.search)
    const v = typeof next === 'function' ? next(read(p)) : next
    const entries = isPlainObject(init) ? Object.keys({ ...init, ...v }).map((k) => [k, v[k], init[k]]) : [[name, v, init]]
    for (const [k, x, d] of entries) {
      if (same(x ?? '', d ?? '')) p.delete(k)
      else p.set(k, encode(x ?? ''))
    }
    setParams(p, { replace: true })
  }, [name, init, read, setParams])
  return [value, set]
}

/** Run a mutating request with busy/error state. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const run = useCallback(async (fn) => {
    setBusy(true)
    setError(null)
    try {
      return await fn()
    } catch (e) {
      setError(errorMessage(e))
      throw e
    } finally {
      setBusy(false)
    }
  }, [])
  return { busy, error, setError, run }
}

/**
 * Shared reference data (villages, talukas, lookups, volunteers), cached per page load.
 * Several pickers on one page ask for the same list at the same moment; they share one request
 * (pending) instead of each sending their own.
 */
const cache = new Map()
const pending = new Map()

function loadRefData(url, params, k) {
  if (pending.has(k)) return pending.get(k)
  const p = api.get(url, { params })
    .then((r) => { cache.set(k, r.data); return r.data })
    .finally(() => pending.delete(k))
  pending.set(k, p)
  return p
}

export function useRefData(url, params) {
  const k = url + JSON.stringify(params || {})
  const [data, setData] = useState(cache.get(k) || null)
  useEffect(() => {
    let alive = true
    const load = () => {
      loadRefData(url, params, k).then((d) => { if (alive) setData(d) }).catch(() => {})
    }
    if (cache.has(k)) setData(cache.get(k))
    else load()
    const onInvalidate = () => {
      cache.delete(k)
      load()
    }
    window.addEventListener('ref-data-invalidated', onInvalidate)
    return () => {
      alive = false
      window.removeEventListener('ref-data-invalidated', onInvalidate)
    }
  }, [k]) // eslint-disable-line react-hooks/exhaustive-deps
  return data
}

export function invalidateRefData() {
  cache.clear()
  pending.clear()
  window.dispatchEvent(new Event('ref-data-invalidated'))
}

export const useVillages = () => { const d = useRefData('/villages'); return Array.isArray(d) ? d : [] }
export const useTalukas = () => { const d = useRefData('/talukas'); return Array.isArray(d) ? d : [] }
export const useVolunteers = () => { const d = useRefData('/volunteers'); return Array.isArray(d) ? d : [] }
export function useLookups(type) {
  const d = useRefData('/config/lookups', { type })
  return Array.isArray(d) ? d : []
}
export function lookupLabel(list, code) {
  const item = list.find((l) => l.code === code)
  if (!item) return code
  return getLang() === 'mr' && item.label_mr ? item.label_mr : item.label
}
