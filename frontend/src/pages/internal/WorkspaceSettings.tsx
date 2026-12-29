import { useRef, useState } from 'react'
import {
  Settings, UserRound, Palette, CalendarClock, Bell, ShieldCheck,
  Database, CircleHelp, X, ArrowUpRight, LogOut,
} from 'lucide-react'
import type { StaffUser } from '../../api/staffAuth'
import { defaults, workspaceDate } from './workspacePreferences'
import type { Preferences } from './workspacePreferences'
import './WorkspaceSettings.css'

const categories = [
  ['Account', UserRound],
  ['Appearance', Palette],
  ['Dates & time', CalendarClock],
  ['Alerts & monitoring', Bell],
  ['Access & security', ShieldCheck],
  ['Data & privacy', Database],
  ['Help', CircleHelp],
] as const

type Destination = 'contacts' | 'monitoring' | 'alerts' | 'matches'
type Props = {
  user: StaffUser | undefined
  role: string
  values: Preferences
  save: (values: Preferences, reset?: boolean) => void
  temporary: boolean
  navigate: (target: Destination) => void
  logout: () => Promise<void>
  loggingOut: boolean
}

export default function WorkspaceSettings({
  user, role, values, save, temporary, navigate, logout, loggingOut,
}: Props) {
  const modal = useRef<HTMLDialogElement>(null)
  const [category, setCategory] = useState<string>('Account')
  const [confirmReset, setConfirmReset] = useState(false)
  const [feedback, setFeedback] = useState('')

  function select(label: string) {
    setCategory(label)
    setConfirmReset(false)
    setFeedback('')
  }

  function change(update: Partial<Preferences>) {
    save({ ...values, ...update })
    setFeedback('Saved in this browser.')
  }

  function link(target: Destination, label: string) {
    return (
      <button type="button" className="prefs-action" onClick={() => {
        modal.current?.close()
        navigate(target)
      }}>
        {label} <ArrowUpRight size={16} aria-hidden="true" />
      </button>
    )
  }

  function toggle(key: 'darkMode' | 'largeText' | 'reduceMotion' | 'illustration' | 'maskName', label: string) {
    return (
      <label className="prefs-row">
        {label}
        <input type="checkbox" role="switch" checked={values[key]}
          onChange={e => change({ [key]: e.target.checked })} />
      </label>
    )
  }

  function download() {
    const file = new Blob([JSON.stringify(values, null, 2)], { type: 'application/json' })
    const url = URL.createObjectURL(file)
    const a = document.createElement('a')
    a.href = url
    a.download = 'EstateGuard-preferences.json'
    a.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return (
    <>
      <button type="button" className="eg-settings-trigger" aria-haspopup="dialog"
        onClick={() => { select(user ? 'Account' : 'Access & security'); modal.current?.showModal() }}>
        <Settings size={20} aria-hidden="true" /> Settings
      </button>
      <dialog className="eg-settings" ref={modal} aria-labelledby="prefs-title">
        <header>
          <h2 id="prefs-title">Settings</h2>
          <button type="button" aria-label="Close settings" onClick={() => modal.current?.close()}>
            <X size={20} />
          </button>
        </header>
        <div className="prefs-body">
          <nav aria-label="Settings categories">
            {categories.filter(([label]) => user || label === 'Access & security').map(([label, Icon]) => (
              <button key={label} type="button" aria-pressed={category === label}
                onClick={() => select(label)}>
                <Icon size={18} aria-hidden="true" /> {label}
              </button>
            ))}
          </nav>
          <section aria-labelledby="prefs-category" key={category}>
            <h3 id="prefs-category">{category}</h3>
            {user && category === 'Account' && (
              <>
                <p>Your internal account details come from EstateGuard.</p>
                <dl>
                  <div><dt>First name</dt><dd>{user.first_name || '—'}</dd></div>
                  <div><dt>Username</dt><dd>{user.username}</dd></div>
                  <div><dt>Access level</dt><dd>{role}</dd></div>
                </dl>
                <button className="prefs-action" onClick={() => select('Access & security')}>
                  Review account access
                </button>
              </>
            )}
            {category === 'Appearance' && (
              <>
                <p>Personalise the dashboard on this device.</p>
                {toggle('darkMode', 'Dark mode')}
                <label className="prefs-row">Accent colour
                  <select value={values.accent} onChange={e => change({ accent: e.target.value })}>
                    <option value="gold">Ice blue</option><option value="teal">Steel blue</option>
                  </select>
                </label>
                <label className="prefs-row">Table spacing
                  <select value={values.density} onChange={e => change({ density: e.target.value })}>
                    <option value="comfortable">Comfortable</option><option value="compact">Compact</option>
                  </select>
                </label>
                {toggle('largeText', 'Larger table and navigation text')}
                {toggle('illustration', 'Overview illustration')}
                {toggle('reduceMotion', 'Reduce motion')}
              </>
            )}
            {category === 'Dates & time' && (
              <>
                <p>Applies to newspaper publication dates and collection history. Monitoring schedules stay unchanged.</p>
                <label className="prefs-row">Time zone
                  <select value={values.zone} onChange={e => change({ zone: e.target.value })}>
                    <option value="Asia/Kolkata">India (IST)</option>
                    <option value="Asia/Singapore">Singapore (SGT)</option>
                    <option value="UTC">UTC</option>
                  </select>
                </label>
                <label className="prefs-row">Clock
                  <select value={values.clock} onChange={e => change({ clock: e.target.value })}>
                    <option value="12">12-hour</option><option value="24">24-hour</option>
                  </select>
                </label>
                <label className="prefs-row">Date format
                  <select value={values.dateFormat} onChange={e => change({ dateFormat: e.target.value })}>
                    <option value="written">25 Dec 2026</option><option value="numeric">25/12/2026</option>
                  </select>
                </label>
                <p className="prefs-note">Example · {workspaceDate('2026-12-25T15:56:07Z', values, true)}</p>
              </>
            )}
            {user && category === 'Alerts & monitoring' && (
              <>
                <p>WhatsApp and email delivery depend on verified contact consent and server configuration.</p>
                <p>Opening a workspace leaves this page. Save any unfinished edits first.</p>
                {link('contacts', 'Company contacts and consent')}
                {link('alerts', user.role === 'EMPLOYEE' ? 'Company alerts' : 'Company alerts and delivery reports')}
                {link('monitoring', 'Monitoring runs and schedules')}
                {link('matches', 'Property match reviews')}
              </>
            )}
            {category === 'Access & security' && (
              <>
                {user ? (
                  <>
                    <p className="prefs-note">Signed in as {user.username} · {role}</p>
                    <p>{user.role === 'EMPLOYEE'
                      ? 'You can inspect records and view company alerts. Managers and System Owners handle confirmation and delivery reports.'
                      : 'You can review property matches and inspect delivery reports. Conflicting evidence blocks confirmation.'}</p>
                    <p>Contact your system administrator for password or access changes.</p>
                  </>
                ) : <p>Account details are unavailable. You can still sign out.</p>}
                <button className="prefs-action" disabled={loggingOut} onClick={() => {
                  modal.current?.close()
                  void logout()
                }}><LogOut size={16} /> {loggingOut ? 'Signing out…' : 'Sign out'}</button>
              </>
            )}
            {category === 'Data & privacy' && (
              <>
                <p>Preferences apply to your account in this browser. Export and reset affect personal settings only.</p>
                {toggle('maskName', 'Hide name in sidebar and welcome message')}
                <button className="prefs-action" onClick={download}>Export preferences (JSON)</button>
                {confirmReset ? (
                  <div className="prefs-note">
                    Restore the default appearance, date and privacy settings?
                    <button className="prefs-action" onClick={() => {
                      save(defaults, true)
                      setConfirmReset(false)
                      setFeedback('Default preferences restored.')
                    }}>Restore defaults</button>
                    <button className="prefs-action" onClick={() => setConfirmReset(false)}>Cancel</button>
                  </div>
                ) : (
                  <button className="prefs-action" onClick={() => setConfirmReset(true)}>Reset preferences…</button>
                )}
              </>
            )}
            {category === 'Help' && (
              <>
                <details open><summary>Why did a collection fail with zero failed files?</summary>
                  <p>A run can stop before any files arrive. Check Collection history for the run status.</p></details>
                <details><summary>How does a notice become an alert?</summary>
                  <p>A reviewer checks the notice and property details. A manager or owner confirms the match before an alert is created.</p></details>
                <details><summary>Where are my settings saved?</summary>
                  <p>Personal preferences stay in this browser. Clearing site data removes them. Press Escape to close this panel.</p></details>
              </>
            )}
            <p role="status">{temporary ? 'Storage unavailable. Changes apply to this session only.' : feedback}</p>
          </section>
        </div>
      </dialog>
    </>
  )
}
