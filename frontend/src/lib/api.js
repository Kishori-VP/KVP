import axios from 'axios'
import { t } from './i18n'

const TOKEN_KEY = 'kvp_token'

export function getToken() {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    /* storage unavailable (private mode) - session ends on reload */
  }
}

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || '/api/v1',
  timeout: 90000, // 90s timeout to survive Render free tier cold-starts
})

let wakingTimeout = null

api.interceptors.request.use((config) => {
  const token = getToken()
  if (token) config.headers.Authorization = `Bearer ${token}`

  // Notify UI if request is taking longer than 2.5s (likely Render cold-start)
  if (!wakingTimeout) {
    wakingTimeout = setTimeout(() => {
      window.dispatchEvent(new CustomEvent('kvp:backend-waking', { detail: { waking: true } }))
    }, 2500)
  }

  return config
})

api.interceptors.response.use(
  (res) => {
    if (wakingTimeout) {
      clearTimeout(wakingTimeout)
      wakingTimeout = null
    }
    window.dispatchEvent(new CustomEvent('kvp:backend-waking', { detail: { waking: false } }))
    return res
  },
  async (err) => {
    if (wakingTimeout) {
      clearTimeout(wakingTimeout)
      wakingTimeout = null
    }

    const config = err.config || {}
    const method = (config.method || 'get').toLowerCase()
    const isIdempotent = method === 'get' || method === 'head' || method === 'options'
    const isColdStart =
      !err.response ||
      err.response.status === 502 ||
      err.response.status === 503 ||
      err.response.status === 504 ||
      err.code === 'ECONNABORTED'

    // Automatically retry up to 2 times for cold-start wake-up errors (idempotent read requests only)
    if (isIdempotent && isColdStart && (config._retryCount || 0) < 2) {
      config._retryCount = (config._retryCount || 0) + 1
      window.dispatchEvent(new CustomEvent('kvp:backend-waking', { detail: { waking: true } }))
      await new Promise((resolve) => setTimeout(resolve, 3000))
      return api(config)
    }

    window.dispatchEvent(new CustomEvent('kvp:backend-waking', { detail: { waking: false } }))

    if (err.response?.status === 401 && !err.config?.url?.includes('/auth/login')) {
      setToken(null)
      window.dispatchEvent(new Event('kvp:logout'))
    }
    return Promise.reject(err)
  },
)

/** Server messages that carry names: [pattern, translation key, names of the captured parts]. */
const SERVER_MESSAGES = [
  [/^Taluka (.+) already exists in (.+) district$/, 'Taluka {name} already exists in {district} district', ['name', 'district']],
  [/^(.+) is already in the external girls list \((.*)\)$/, '{name} is already in the external girls list ({place})', ['name', 'place']],
  [/^Date of birth gives an age of (-?\d+)\. A girl must be (\d+) to (\d+) years old; check the year\.$/,
    'Date of birth gives an age of {age}. A girl must be {min} to {max} years old; check the year.', ['age', 'min', 'max']],
]

/** Readable name of a request field in validation errors ("household.phone" → "Family mobile"). */
const FIELD_LABELS = {
  phone: 'Mobile', 'household.phone': 'Family mobile', alt_phone: 'Alternate mobile', mobile: 'Mobile',
  alternate_mobile: 'Alternate number', alternate_phone: 'Alternate mobile', 'contact.alternate_phone': 'Alternate mobile',
  dob: 'Date of birth', standard: 'Class / standard', age: 'Age (years)', name: 'Name',
}

/** Human-readable message from a FastAPI error response, in the chosen language when a translation exists. */
export function errorMessage(err) {
  const detail = err?.response?.data?.detail
  if (!detail && err?.response?.status === 413) return t('The file is too large to upload (limit 4 MB). Please choose a smaller file.')
  if (!detail) return err?.message || t('Something went wrong')

  const cleanMsg = (msg) => {
    if (typeof msg !== 'string') return msg
    msg = msg.replace(/^Value error, /, '')
    if (msg.includes("String should match pattern '^[6-9]")) {
      return t('Mobile number must be a valid 10-digit number starting with 6, 7, 8, or 9')
    }
    for (const [pattern, key, names] of SERVER_MESSAGES) {
      const m = msg.match(pattern)
      if (m) return t(key, Object.fromEntries(names.map((n, i) => [n, m[i + 1]])))
    }
    return t(msg)
  }

  if (typeof detail === 'string') return cleanMsg(detail)
  if (Array.isArray(detail)) {
    return detail.map((d) => {
      const field = (d.loc || []).slice(1).join('.')
      // Model-level checks (e.g. date of birth) carry no field name; their message says it all.
      if (!field) return cleanMsg(d.msg)
      return `${t(FIELD_LABELS[field] || field)}: ${cleanMsg(d.msg)}`
    }).join('; ')
  }
  if (detail.validation_errors) return detail.validation_errors.map(cleanMsg).join('; ')
  if (detail.message) return cleanMsg(detail.message)
  return JSON.stringify(detail)
}

/** Download a file endpoint (PDF/Excel) with auth. */
export async function download(url, params = {}, fallbackName = 'download') {
  const res = await api.get(url, { params, responseType: 'blob' })
  const cd = res.headers['content-disposition'] || ''
  // Prefer the UTF-8 form (filename*=UTF-8''…), which keeps Marathi and other non-ASCII names.
  const utf8 = cd.match(/filename\*=UTF-8''([^;]+)/i)
  const plain = cd.match(/filename="?([^";]+)"?/)
  let name = fallbackName
  try {
    if (utf8) name = decodeURIComponent(utf8[1])
    else if (plain) name = plain[1]
  } catch { /* malformed header: keep the fallback */ }
  const href = URL.createObjectURL(res.data)
  const a = document.createElement('a')
  a.href = href
  a.download = name
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(href), 1000)
}

/** Drop empty values so they are not sent as query params. */
export function clean(params) {
  return Object.fromEntries(Object.entries(params).filter(([, v]) => v !== '' && v !== null && v !== undefined))
}

export default api
