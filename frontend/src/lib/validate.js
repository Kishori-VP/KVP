import { t } from './i18n'

/** Same cleaning as the server: spaces, dashes, +91 and a leading 0 are dropped. */
export function cleanMobile(value) {
  let d = String(value ?? '').replace(/[\s\-().]/g, '').replace(/^\+/, '')
  if (d.length === 12 && d.startsWith('91')) d = d.slice(2)
  else if (d.length === 11 && d.startsWith('0')) d = d.slice(1)
  return d
}

/** Error text for a mobile number, or null when it is empty or valid. */
export function mobileError(value) {
  if (!String(value ?? '').trim()) return null
  return /^[6-9]\d{9}$/.test(cleanMobile(value))
    ? null
    : t('Mobile number must be a valid 10-digit number starting with 6, 7, 8, or 9')
}

export const GIRL_MIN_AGE = 5
export const GIRL_MAX_AGE = 30

/** Error text for a girl's date of birth (yyyy-mm-dd), or null when it is empty or valid. */
export function dobError(value) {
  if (!value) return null
  const dob = new Date(`${value}T00:00:00`)
  if (Number.isNaN(dob.getTime())) return null
  const now = new Date()
  if (dob > now) return t('Date of birth cannot be in the future')
  let age = now.getFullYear() - dob.getFullYear()
  if (now.getMonth() < dob.getMonth() || (now.getMonth() === dob.getMonth() && now.getDate() < dob.getDate())) age -= 1
  if (age < GIRL_MIN_AGE || age > GIRL_MAX_AGE) {
    return t('Date of birth gives an age of {age}. A girl must be {min} to {max} years old; check the year.', { age, min: GIRL_MIN_AGE, max: GIRL_MAX_AGE })
  }
  return null
}

/** Error text for a class / standard, or null. Numbers must be 1–12; course names (B.A.) are allowed. */
export function standardError(value) {
  const v = String(value ?? '').trim()
  if (!/^\d+$/.test(v)) return null
  const n = Number(v)
  return n >= 1 && n <= 12 ? null : t('Class must be from 1 to 12, or a course name such as B.A.')
}

/** yyyy-mm-dd of the youngest and oldest allowed date of birth, for <input type="date" min/max>. */
export function dobBounds() {
  const now = new Date()
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  const max = new Date(now.getFullYear() - GIRL_MIN_AGE, now.getMonth(), now.getDate())
  const min = new Date(now.getFullYear() - GIRL_MAX_AGE - 1, now.getMonth(), now.getDate() + 1)
  return { min: iso(min), max: iso(max) }
}
