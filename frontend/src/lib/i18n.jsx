import { Fragment, createContext, useContext, useEffect, useState } from 'react'
import mr from './mr'

/**
 * Lightweight translation: UI strings are written in English and looked up in the
 * Marathi dictionary, falling back to English when a string has no entry.
 * `t` is a plain function (not a hook) so it also works in module-level label lists
 * and helpers; the provider remounts its subtree when the language changes.
 */

const LANG_KEY = 'kvp_lang'
const DICTS = { mr }
export const LANGUAGES = [
  { value: 'en', label: 'English' },
  { value: 'mr', label: 'मराठी' },
]

function storedLang() {
  try {
    return localStorage.getItem(LANG_KEY) || 'en'
  } catch {
    return 'en'
  }
}

let current = storedLang()

export function getLang() {
  return current
}

/** Translate `text`; `{name}` placeholders are filled from `vars`. */
/**
 * Count strings with a different wording for exactly one ("1 girls" → "1 girl").
 * Keyed by the plural English text; values per language.
 */
const SINGULAR = {
  '{n} girls': { en: '{n} girl', mr: '{n} मुलगी' },
  '{n} boys': { en: '{n} boy', mr: '{n} मुलगा' },
  '{n} gats': { en: '{n} gat', mr: '{n} गट' },
  '{n} activities and visits': { en: '{n} activity or visit', mr: '{n} उपक्रम किंवा भेट' },
  '{n} events attended': { en: '{n} event attended', mr: '{n} कार्यक्रमाला हजर' },
  '{n} home visits done': { en: '{n} home visit done', mr: '{n} गृहभेट झाली' },
  '{n} calls': { en: '{n} call', mr: '{n} कॉल' },
  '{n} villages': { en: '{n} village', mr: '{n} गाव' },
  '{n} groups': { en: '{n} group', mr: '{n} गट' },
  '{n} files': { en: '{n} file', mr: '{n} फाइल' },
  '{n} children': { en: '{n} child', mr: '{n} मूल' },
  '{n} working days': { en: '{n} working day', mr: '{n} कामाचा दिवस' },
  '{n} girls reached': { en: '{n} girl reached', mr: '{n} मुलीपर्यंत पोहोच' },
  '{n} event attendances': { en: '{n} event attendance', mr: '{n} कार्यक्रम हजेरी' },
  '{n} events this month': { en: '{n} event this month', mr: 'या महिन्यात {n} कार्यक्रम' },
  '{n} villages unmapped.': { en: '{n} village unmapped.', mr: '{n} गाव नकाशावर नाही.' },
  '{n} meetings created for {month}.': { en: '{n} meeting created for {month}.', mr: '{month} साठी {n} बैठक तयार केली.' },
  '{n} open case(s)': { en: '{n} open case', mr: null },
  '{n} missing day(s)': { en: '{n} missing day', mr: null },
  '{n} day(s) overdue': { en: '{n} day overdue', mr: null },
  '{n} Volunteer(s)': { en: '{n} Volunteer', mr: null },
  '{n} photo(s) could not be uploaded. Reopen the visit and try again when connected.': {
    en: '{n} photo could not be uploaded. Reopen the visit and try again when connected.', mr: null },
}

const isOne = (n) => n !== undefined && n !== null && Number(String(n).replace(/[,\s]/g, '')) === 1

export function t(text, vars) {
  const one = vars && isOne(vars.n) ? SINGULAR[text]?.[current] : null
  let out = one ?? DICTS[current]?.[text] ?? text
  if (vars) out = out.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m))
  return out
}

/** The name in the current language only: Marathi after switching to मराठी, otherwise English. */
export function bilingual(en, mr) {
  return current === 'mr' ? mr || en : en || mr
}

/**
 * Name of a record (girl, group, village…) in the current language.
 * Girls and groups are entered in Marathi (`name`) and get an English spelling (`name_en`);
 * villages and talukas have an English `name` and a Marathi `name_mr`.
 */
export function localName(obj) {
  if (!obj) return ''
  return current === 'mr' ? obj.name_mr || obj.name || obj.name_en || '' : obj.name_en || obj.name || obj.name_mr || ''
}

const CATEGORY = {
  en: { OPEN: 'Open', OBC: 'OBC', SC: 'SC', ST: 'ST', NT: 'NT' },
  mr: { OPEN: 'खुला', OBC: 'इतर मागास वर्ग', SC: 'अनुसूचित जाती', ST: 'अनुसूचित जमाती', NT: 'भटक्या जमाती' },
}

/** Social category (प्रवर्ग) in the current language. */
export function categoryLabel(code) {
  if (!code) return ''
  return CATEGORY[current]?.[code.toUpperCase()] || code
}

/** Caste in the current language: as entered (Marathi), or its English spelling. */
export function casteLabel(girl) {
  const caste = girl?.custom_fields?.caste
  return current === 'mr' ? caste || '' : girl?.caste_en || caste || ''
}

/** Locale for Intl formatting (Latin digits are kept for readability of figures). */
export function locale() {
  return current === 'mr' ? 'mr-IN-u-nu-latn' : 'en-IN'
}

const LangContext = createContext({ lang: current, setLang: () => {} })

export function LanguageProvider({ children }) {
  const [lang, setLangState] = useState(current)

  useEffect(() => {
    document.documentElement.lang = lang
  }, [lang])

  const setLang = (next) => {
    current = next
    try {
      localStorage.setItem(LANG_KEY, next)
    } catch {
      /* storage unavailable - choice lasts for this page load */
    }
    setLangState(next)
  }

  return (
    <LangContext.Provider value={{ lang, setLang }}>
      <Fragment key={lang}>{children}</Fragment>
    </LangContext.Provider>
  )
}

export function useLang() {
  return useContext(LangContext)
}
