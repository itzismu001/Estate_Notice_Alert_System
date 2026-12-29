import { useState } from 'react'

export const defaults = {
  darkMode: false,
  accent: 'gold',
  density: 'comfortable',
  largeText: false,
  reduceMotion: false,
  illustration: true,
  maskName: false,
  zone: 'Asia/Kolkata',
  clock: '12',
  dateFormat: 'written',
}
export type Preferences = typeof defaults

function read(key: string): Preferences {
  try {
    const p = JSON.parse(localStorage.getItem(key) || '{}')
    return {
      darkMode: p.darkMode === true,
      accent: p.accent === 'teal' ? 'teal' : 'gold',
      density: p.density === 'compact' ? 'compact' : 'comfortable',
      largeText: p.largeText === true,
      reduceMotion: p.reduceMotion === true,
      illustration: p.illustration !== false,
      maskName: p.maskName === true,
      zone: ['Asia/Kolkata', 'UTC', 'Asia/Singapore'].includes(p.zone) ? p.zone : defaults.zone,
      clock: p.clock === '24' ? '24' : '12',
      dateFormat: p.dateFormat === 'numeric' ? 'numeric' : 'written',
    }
  } catch {
    return defaults
  }
}

export function useWorkspacePreferences(username?: string) {
  const key = username ? 'estateguard.preferences.v1.' + encodeURIComponent(username) : ''
  const [saved, setSaved] = useState({ key: '', values: defaults, temporary: false })
  if (key !== saved.key) {
    setSaved({ key, values: key ? read(key) : defaults, temporary: false })
  }
  function save(values: Preferences, reset = false) {
    if (!key) return
    let temporary = false
    try {
      if (reset) localStorage.removeItem(key)
      else localStorage.setItem(key, JSON.stringify(values))
    } catch {
      temporary = true
    }
    setSaved({ key, values, temporary })
  }
  return { values: saved.values, temporary: saved.temporary, save }
}

export function workspaceDate(value: unknown, prefs: Preferences, timestamp = false) {
  if (typeof value !== 'string' || !value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const options: Intl.DateTimeFormatOptions = {
    year: 'numeric', day: '2-digit',
    month: prefs.dateFormat === 'numeric' ? '2-digit' : 'short',
    timeZone: timestamp ? prefs.zone : 'UTC',
  }
  if (timestamp) {
    options.hour = '2-digit'
    options.minute = '2-digit'
    options.hour12 = prefs.clock === '12'
  }
  return new Intl.DateTimeFormat('en-GB', options).format(date)
}
