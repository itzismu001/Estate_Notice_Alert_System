import { useEffect, useRef, useState } from 'react'
import {
  ArrowLeft, UserPlus, Search, Save, RefreshCw,
  Mail, MessageCircle, ShieldCheck,
  ChevronLeft, ChevronRight,
} from 'lucide-react'

import { apiRequest, ApiError } from '../../api/client'
import './CompanyWorkflow.css'
import './ContactManagement.css'

const BASE = '/internal/contacts/'

type Page<T> = {
  count: number
  next: string | null
  previous: string | null
  results: T[]
}

type Company = {
  id: number
  name: string
  company_code: string
  status: string
}

type Contact = {
  id: number
  company: number
  name: string
  designation: string
  email: string
  phone_number: string
  is_active: boolean
  notes: string
}

type Channel = 'WHATSAPP' | 'EMAIL'

type Consent = {
  id: number
  channel: Channel
  destination: string
  status: string
  revision: number
  consent_text: string
  verified_at: string | null
  verification_reference: string
}

type History = {
  id: number
  channel: Channel
  action: string
  revision: number
  reason: string
  destination: string
  actor: number | null
  created_at: string
}

type ConsentAction =
  | 'GRANTED'
  | 'VERIFIED'
  | 'WITHDRAWN'
  | 'VERIFICATION_REVOKED'

type PendingAction = {
  channel: Channel
  action: ConsentAction
  destination: string
  revision: number
}

type ContactForm = {
  company: string
  name: string
  designation: string
  email: string
  phone_number: string
  notes: string
}

const blankForm: ContactForm = {
  company: '',
  name: '',
  designation: '',
  email: '',
  phone_number: '',
  notes: '',
}

const actionLabels: Record<ConsentAction, string> = {
  GRANTED: 'Record consent',
  VERIFIED: 'Record verification',
  WITHDRAWN: 'Withdraw consent',
  VERIFICATION_REVOKED: 'Revoke verification',
}

function statusLabel(status: string) {
  const label = status.replace(/_/g, ' ').toLowerCase()
  return label.charAt(0).toUpperCase() + label.slice(1)
}

function contactForm(record: Contact): ContactForm {
  return {
    company: String(record.company),
    name: record.name,
    designation: record.designation,
    email: record.email,
    phone_number: record.phone_number,
    notes: record.notes,
  }
}

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409) {
      return 'Consent or contact information changed. Reload the contact before retrying.'
    }

    return typeof error.data === 'string'
      ? `Request failed (${error.status}).`
      : JSON.stringify(error.data)
  }

  return error instanceof Error
    ? error.message
    : 'Unable to complete the request.'
}

async function allCompanies() {
  const companies: Company[] = []

  for (let page = 1; page <= 100; page++) {
    const result = await apiRequest<Page<Company>>(
      `/internal/companies/?page=${page}&page_size=100`
    )

    companies.push(...result.results)

    if (!result.next) return companies
  }

  throw new Error('Company list exceeds the supported size.')
}

export default function ContactManagement({
  canManage,
  onChanged,
  refreshKey,
}: {
  canManage: boolean
  onChanged: () => void
  refreshKey: number
}) {
  const [companies, setCompanies] = useState<Company[]>([])
  const [records, setRecords] = useState<Page<Contact> | null>(null)
  const [searchInput, setSearchInput] = useState('')
  const [search, setSearch] = useState('')
  const [companyFilter, setCompanyFilter] = useState('')
  const [page, setPage] = useState(1)

  const [selected, setSelected] = useState<Contact | null>(null)
  const [editing, setEditing] = useState(false)
  const [form, setForm] = useState<ContactForm>(blankForm)

  const [consents, setConsents] = useState<Consent[] | null>(null)
  const [history, setHistory] = useState<Page<History> | null>(null)
  const [historyPage, setHistoryPage] = useState(1)

  const [action, setAction] = useState<PendingAction | null>(null)
  const [reason, setReason] = useState('')
  const [evidence, setEvidence] = useState('')
  const [confirmed, setConfirmed] = useState(false)

  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const actionRef = useRef<HTMLDivElement>(null)
  const errorRef = useRef<HTMLDivElement>(null)
  const detailHeadingRef = useRef<HTMLHeadingElement>(null)
  const listHeadingRef = useRef<HTMLDivElement>(null)
  const returnFocus = useRef(false)

  useEffect(() => {
    if (action) actionRef.current?.focus()
  }, [action])

  useEffect(() => {
    if (error) errorRef.current?.focus()
  }, [error])

  useEffect(() => {
    if (editing) detailHeadingRef.current?.focus()
    else if (returnFocus.current) {
      listHeadingRef.current?.focus()
      returnFocus.current = false
    }
  }, [editing])

  const dirty = JSON.stringify(form) !== JSON.stringify(
    selected ? contactForm(selected) : blankForm
  )

  useEffect(() => {
    let active = true

    allCompanies()
      .then(data => {
        if (active) setCompanies(data)
      })
      .catch(error => {
        if (active) setError(errorMessage(error))
      })

    return () => { active = false }
  }, [refreshKey])

  useEffect(() => {
    let active = true

    const params = new URLSearchParams({
      page: String(page),
      page_size: '20',
    })

    if (search) params.set('search', search)
    if (companyFilter) params.set('company_id', companyFilter)

    apiRequest<Page<Contact>>(`${BASE}?${params}`)
      .then(data => {
        if (active) setRecords(data)
      })
      .catch(error => {
        if (active) setError(errorMessage(error))
      })

    return () => { active = false }
  }, [page, search, companyFilter, refreshKey])

  async function run(task: () => Promise<void>) {
    setBusy(true)
    setError('')
    setMessage('')

    try {
      await task()
    } catch (error) {
      setError(errorMessage(error))
    } finally {
      setBusy(false)
    }
  }

  function updateField(key: keyof ContactForm, value: string) {
    setForm(previous => ({
      ...previous,
      [key]: value,
    }))
  }

  function discardAllowed() {
    if (dirty && !window.confirm('Discard unsaved contact changes?')) return false
    return !(action && (reason.trim() || evidence.trim() || confirmed))
      || window.confirm('Discard the unfinished consent action?')
  }

  function resetAction() {
    setAction(null)
    setReason('')
    setEvidence('')
    setConfirmed(false)
  }

  function newContact() {
    if (!discardAllowed()) return

    setSelected(null)
    setForm({ ...blankForm })
    setEditing(true)
    setConsents(null)
    setHistory(null)
    setHistoryPage(1)
    setError('')
    setMessage('')
    resetAction()
  }

  function closeContact() {
    if (busy || !discardAllowed()) return
    returnFocus.current = true
    setEditing(false)
    setSelected(null)
    setForm({ ...blankForm })
    setConsents(null)
    setHistory(null)
    setHistoryPage(1)
    resetAction()
    setError('')
    setMessage('')
  }

  async function readHistory(id: number, nextPage = 1) {
    const result = await apiRequest<Page<History>>(
      `${BASE}${id}/consent-history/?page=${nextPage}`
    )

    setHistory(result)
    setHistoryPage(nextPage)
  }

  async function loadConsent(id: number) {
    setConsents(null)
    setHistory(null)

    if (!canManage) return

    const result = await apiRequest<Consent[]>(
      `${BASE}${id}/consents/`
    )

    setConsents(result)

    await readHistory(id)
  }

  async function openContact(id: number) {
    if (!discardAllowed()) return

    await run(async () => {
      const record = await apiRequest<Contact>(`${BASE}${id}/`)

      setSelected(record)
      setForm(contactForm(record))
      setEditing(true)
      resetAction()

      await loadConsent(record.id)
    })
  }

  async function saveContact() {
    if (!canManage) return

    if (!form.company || !form.name.trim()) {
      setError('Company and contact name are required.')
      return
    }

    if (!form.email.trim() && !form.phone_number.trim()) {
      setError('Enter at least one contact destination.')
      return
    }

    if (form.phone_number && !/^\+[1-9]\d{7,14}$/.test(
      form.phone_number.trim()
    )) {
      setError('Enter phone number with country code, for example +91.')
      return
    }

    await run(async () => {
      const values = {
        name: form.name.trim(),
        designation: form.designation.trim(),
        email: form.email.trim(),
        phone_number: form.phone_number.trim(),
        notes: form.notes.trim(),
      }

      let body: Record<string, unknown> = {
        ...values,
        company: Number(form.company),
        is_active: true,
      }

      if (selected) {
        body = Object.fromEntries(
          Object.entries(values).filter(([key, value]) =>
            selected[key as keyof Contact] !== value
          )
        )

        if (Object.keys(body).length === 0) {
          setMessage('No contact changes to save.')
          return
        }

        if (
          body.email !== undefined ||
          body.phone_number !== undefined ||
          body.name !== undefined
        ) {
          if (!window.confirm(
            'Changing identity or contact destinations may invalidate existing consent. Continue?'
          )) return
        }
      }

      const record = await apiRequest<Contact>(
        selected ? `${BASE}${selected.id}/` : BASE,
        {
          method: selected ? 'PATCH' : 'POST',
          body: JSON.stringify(body),
        }
      )

      setSelected(record)
      setForm(contactForm(record))
      resetAction()

      setMessage('Contact information saved.')
      onChanged()

      await loadConsent(record.id)
    })
  }

  async function changeActive() {
    if (!selected || !canManage || dirty) return

    if (!window.confirm(
      selected.is_active
        ? 'Deactivate this contact? Existing consent will be invalidated.'
        : 'Reactivate this contact? Previous consent will not be restored.'
    )) return

    await run(async () => {
      const record = await apiRequest<Contact>(
        `${BASE}${selected.id}/`,
        {
          method: 'PATCH',
          body: JSON.stringify({
            is_active: !selected.is_active,
          }),
        }
      )

      setSelected(record)
      setForm(contactForm(record))
      resetAction()

      setMessage(
        record.is_active ? 'Contact reactivated.' : 'Contact deactivated.'
      )

      onChanged()
      await loadConsent(record.id)
    })
  }

  function startAction(
    channel: Channel,
    decision: ConsentAction,
    consent?: Consent,
  ) {
    if (!selected || !canManage || dirty) return

    const currentDestination = channel === 'WHATSAPP'
      ? selected.phone_number
      : selected.email

    const activating =
      decision === 'GRANTED' || decision === 'VERIFIED'

    const destination = activating
      ? currentDestination
      : consent?.destination ?? ''

    if (!destination) {
      setError('No destination is available for this channel.')
      return
    }

    setAction({
      channel,
      action: decision,
      destination,
      revision: consent?.revision ?? 0,
    })

    setReason('')
    setEvidence('')
    setConfirmed(false)
    setError('')
    setMessage('')
  }

  async function applyAction() {
    if (!selected || !action || !canManage || dirty) return

    if (!reason.trim()) {
      setError('Enter a reason for this action.')
      return
    }

    const needsEvidence =
      action.action === 'GRANTED' || action.action === 'VERIFIED'

    if (needsEvidence && (!evidence.trim() || !confirmed)) {
      setError('Record and confirm the actual supporting evidence.')
      return
    }

    if (!window.confirm(
      `${actionLabels[action.action]} for ${action.destination}?`
    )) return

    await run(async () => {
      const body: Record<string, unknown> = {
        channel: action.channel,
        action: action.action,
        expected_revision: action.revision,
        expected_destination: action.destination,
        reason: reason.trim(),
      }

      if (action.action === 'GRANTED') {
        body.consent_text = evidence.trim()
      }

      if (action.action === 'VERIFIED') {
        body.verification_reference = evidence.trim()
      }

      await apiRequest<Consent>(
        `${BASE}${selected.id}/consent-actions/`,
        {
          method: 'POST',
          body: JSON.stringify(body),
        }
      )

      setMessage('Consent action recorded successfully.')
      resetAction()

      await loadConsent(selected.id)
    })
  }

  const selectedCompany = companies.find(
    company => company.id === selected?.company
  )

  return (
    <section className="eg-panel ct-management">
      {editing && (
        <div className="ct-back">
          <button type="button" className="cw-link" disabled={busy} onClick={closeContact}>
            <ArrowLeft size={16} strokeWidth={1.5} aria-hidden="true" />
            Back to contacts
          </button>
        </div>
      )}

      {(error || message) && (
        <div className="ct-feedback">
          {error && (
            <div className="eg-error" role="alert" ref={errorRef} tabIndex={-1}>{error}</div>
          )}
          {message && (
            <div className="cw-success" role="status">{message}</div>
          )}
        </div>
      )}

      {!editing && (
        <div className="cw-body">
          <div className="cw-heading ct-toolbar">
            <div ref={listHeadingRef} tabIndex={-1} className="ct-count">
              {records ? `${records.count} ${records.count === 1 ? 'contact' : 'contacts'}` : 'Contact directory'}
            </div>

            {canManage && (
              <button
                className="eg-primary-action"
                disabled={busy}
                onClick={newContact}
              >
                <UserPlus size={16} strokeWidth={1.5} aria-hidden="true" /> Add contact
              </button>
            )}
          </div>

          <div className="ct-filters">
            <form onSubmit={event => {
              event.preventDefault()
              setPage(1)
              setSearch(searchInput.trim())
            }}>
              <input
                type="search"
                aria-label="Search contacts by name, company, email or phone"
                placeholder="Name, company, email or phone"
                value={searchInput}
                onChange={event => setSearchInput(event.target.value)}
              />

              <button className="ct-secondary" type="submit">
                <Search size={16} strokeWidth={1.5} aria-hidden="true" /> Search
              </button>
            </form>

            <select
              aria-label="Filter by company"
              value={companyFilter}
              onChange={event => {
                setCompanyFilter(event.target.value)
                setPage(1)
              }}
            >
              <option value="">All companies</option>

              {companies.map(company => (
                <option key={company.id} value={company.id}>
                  {company.name}
                </option>
              ))}
            </select>
          </div>

          {!records ? (
            <p className="ct-help" role="status">
              {error ? 'Contacts could not be loaded' : 'Loading contacts…'}
            </p>
          ) : (
            <>
              <div className="eg-table-scroll">
                <table className="eg-table" aria-label="Company contacts">
                  <thead>
                    <tr>
                      <th>Contact</th>
                      <th>Company</th>
                      <th>Destinations</th>
                      <th>Status</th>
                      <th>Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {records.results.map(record => (
                      <tr key={record.id}>
                        <td>
                          <strong>{record.name}</strong>
                          <small className="ct-muted">
                            {record.designation}
                          </small>
                        </td>
                        <td>
                          {companies.find(
                            item => item.id === record.company
                          )?.name ?? `Company #${record.company}`}
                        </td>
                        <td>
                          {record.email || '—'}
                          <small className="ct-muted">
                            {record.phone_number || '—'}
                          </small>
                        </td>
                        <td>
                          <span className="ct-state" data-state={record.is_active ? 'positive' : 'muted'}>
                            {record.is_active ? 'Active' : 'Inactive'}
                          </span>
                        </td>
                        <td>
                          <button
                            className="cw-link"
                            disabled={busy}
                            aria-label={`${canManage ? 'Manage' : 'View'} ${record.name}`}
                            onClick={() => void openContact(record.id)}
                          >
                            {canManage ? 'Manage' : 'View'}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                {records.count === 0 && (
                  <div className="eg-empty">
                    {search || companyFilter ? 'No contacts match these filters' : 'No company contacts registered'}
                    {(search || companyFilter) && (
                      <button type="button" className="cw-link ct-clear" onClick={() => {
                        setSearchInput('')
                        setSearch('')
                        setCompanyFilter('')
                        setPage(1)
                      }}>Clear filters</button>
                    )}
                  </div>
                )}
              </div>

              <div className="eg-pagination">
                <button
                  disabled={!records.previous}
                  onClick={() => setPage(previous => previous - 1)}
                >
                  <ChevronLeft size={16} strokeWidth={1.5} aria-hidden="true" /> Previous
                </button>

                <span>{records.results.length > 0
                  ? `${(page - 1) * 20 + 1}–${(page - 1) * 20 + records.results.length} of ${records.count}`
                  : `Page ${page} · ${records.count} contacts`}</span>

                <button
                  disabled={!records.next}
                  onClick={() => setPage(previous => previous + 1)}
                >
                  Next <ChevronRight size={16} strokeWidth={1.5} aria-hidden="true" />
                </button>
              </div>
            </>
          )}
        </div>
      )}

      {editing && (
        <div className="cw-body">
          <div className="cw-heading ct-detail-heading">
            <div>
              <h2 ref={detailHeadingRef} tabIndex={-1}>{selected ? selected.name : 'Register contact'}</h2>
              {selected && (
                <p className="ct-contact-meta">
                  {selectedCompany?.name ?? `Company #${selected.company}`}
                  <span className="ct-state" data-state={selected.is_active ? 'positive' : 'muted'}>
                    {selected.is_active ? 'Active' : 'Inactive'}
                  </span>
                </p>
              )}
            </div>

            {selected && (
              <button
                className="cw-link"
                disabled={busy}
                onClick={() => void openContact(selected.id)}
              >
                <RefreshCw size={16} strokeWidth={1.5} aria-hidden="true" /> Reload contact
              </button>
            )}
          </div>

          <fieldset disabled={!canManage || busy}>
            <div className="ct-grid">
              <label>
                <span>Company</span>
                <select
                  disabled={selected !== null}
                  value={form.company}
                  onChange={event =>
                    updateField('company', event.target.value)
                  }
                >
                  <option value="">Select company</option>

                  {companies.filter(company =>
                    company.status === 'ACTIVE' ||
                    company.id === selected?.company
                  ).map(company => (
                    <option key={company.id} value={company.id}>
                      {company.name}
                    </option>
                  ))}
                </select>
              </label>

              {([
                ['name', 'Full name', 'text'],
                ['designation', 'Designation', 'text'],
                ['email', 'Email address', 'email'],
                ['phone_number', 'WhatsApp / Phone number', 'tel'],
              ] as const).map(([key, label, type]) => (
                <label key={key}>
                  <span>{label}</span>
                  <input
                    type={type}
                    value={form[key]}
                    onChange={event =>
                      updateField(key, event.target.value)
                    }
                    placeholder={type === 'tel' ? '+91XXXXXXXXXX' : ''}
                  />
                </label>
              ))}

              <label className="ct-notes">
                <span>Notes</span>
                <textarea
                  value={form.notes}
                  onChange={event =>
                    updateField('notes', event.target.value)
                  }
                />
              </label>
            </div>
          </fieldset>

          {canManage && (
            <div className="cw-actions">
              {selected && (
                <button
                  className={selected.is_active ? 'cw-reject' : 'cw-return'}
                  disabled={busy || dirty}
                  onClick={() => void changeActive()}
                >
                  {selected.is_active ? 'Deactivate' : 'Reactivate'}
                </button>
              )}

              <button
                className="eg-primary-action"
                disabled={busy}
                onClick={() => void saveContact()}
              >
                <Save size={16} strokeWidth={1.5} aria-hidden="true" /> Save contact
              </button>
            </div>
          )}

          {selected && canManage && (
            <>
              <div className="ct-section">
                <h3>Notification consent</h3>
                <p className="ct-help">
                  Contact registration does not grant notification consent.
                  Record consent and destination verification separately.
                </p>

                {dirty && (
                  <p className="cw-returned">
                    Save contact changes before managing consent.
                  </p>
                )}

                {consents === null ? (
                  <p className="ct-help" role="status">
                    {busy ? 'Loading consent records…' : 'Consent records unavailable. Reload the contact to retry.'}
                  </p>
                ) : (
                  <div className="ct-grid ct-channel-grid">
                    {(['WHATSAPP', 'EMAIL'] as Channel[]).map(channel => {
                      const consent = consents.find(
                        record => record.channel === channel
                      )

                      const destination = channel === 'WHATSAPP'
                        ? selected.phone_number
                        : selected.email

                      const active =
                        selected.is_active &&
                        selectedCompany?.status === 'ACTIVE'

                      const verified = Boolean(
                        consent?.verified_at &&
                        consent.destination === destination
                      )

                      const granted =
                        consent?.status === 'GRANTED' &&
                        consent.destination === destination

                      const blocked = busy || dirty

                      return (
                        <div className="ct-consent-card" key={channel}>
                          <div className="ct-channel-heading">
                            <h3>
                              {channel === 'WHATSAPP'
                                ? <MessageCircle size={16} strokeWidth={1.5} aria-hidden="true" />
                                : <Mail size={16} strokeWidth={1.5} aria-hidden="true" />}
                              {channel === 'WHATSAPP' ? 'WhatsApp' : 'Email'}
                            </h3>
                            {consent && <small className="ct-revision">Rev. {consent.revision}</small>}
                          </div>

                          <p className="ct-destination">{destination || 'No destination configured'}</p>

                          <dl className="ct-channel-states">
                            <div>
                              <dt>Consent</dt>
                              <dd className="ct-state" data-state={granted ? 'positive' : 'muted'}>
                                {consent ? statusLabel(consent.status) : 'Not recorded'}
                              </dd>
                            </div>
                            <div>
                              <dt>Verification</dt>
                              <dd className="ct-state" data-state={verified ? 'positive' : 'muted'}>
                                {verified ? 'Verified' : 'Not verified'}
                              </dd>
                            </div>
                          </dl>

                          {consent && consent.destination !== destination && (
                            <p className="ct-help">Recorded consent belongs to a different destination.</p>
                          )}

                          <p className="ct-help ct-eligibility">
                            {active && granted && verified
                              ? 'Consent and verification recorded. The backend checks final delivery eligibility.'
                              : 'Delivery requirements are not complete.'}
                          </p>

                          <div className="ct-consent-actions">
                            {consent?.status !== 'GRANTED' && (
                              <button
                                className="ct-secondary"
                                disabled={blocked || !active || !destination}
                                onClick={() => startAction(
                                  channel, 'GRANTED', consent
                                )}
                              >
                                Record consent
                              </button>
                            )}

                            {consent?.status === 'GRANTED' && !verified && (
                              <button
                                className="ct-secondary"
                                disabled={blocked || !active || !destination}
                                onClick={() => startAction(
                                  channel, 'VERIFIED', consent
                                )}
                              >
                                <ShieldCheck size={16} strokeWidth={1.5} aria-hidden="true" /> Record verification
                              </button>
                            )}

                            {consent && consent.status !== 'WITHDRAWN' && (
                              <button
                                className="cw-reject"
                                disabled={blocked}
                                onClick={() => startAction(
                                  channel, 'WITHDRAWN', consent
                                )}
                              >
                                Withdraw consent
                              </button>
                            )}

                            {consent?.verified_at && (
                              <button
                                className="cw-return"
                                disabled={blocked}
                                onClick={() => startAction(
                                  channel, 'VERIFICATION_REVOKED', consent
                                )}
                              >
                                Revoke verification
                              </button>
                            )}
                          </div>
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>

              {action && (
                <div className="ct-section ct-action-form" ref={actionRef} tabIndex={-1}>
                  <h3>{actionLabels[action.action]}</h3>

                  <p className="ct-help">
                    {action.channel === 'WHATSAPP' ? 'WhatsApp' : 'Email'} · {action.destination}
                  </p>

                  <label className="cw-reason">
                    Reason
                    <textarea
                      maxLength={2000}
                      value={reason}
                      onChange={event => setReason(event.target.value)}
                      placeholder="Enter the reason for this action"
                    />
                  </label>

                  {['GRANTED', 'VERIFIED'].includes(action.action) && (
                    <>
                      <label className="cw-reason">
                        {action.action === 'GRANTED'
                          ? 'Recorded consent evidence'
                          : 'Destination verification reference'}

                        <textarea
                          maxLength={action.action === 'GRANTED' ? 5000 : 500}
                          value={evidence}
                          onChange={event => setEvidence(event.target.value)}
                          placeholder="Enter actual supporting evidence"
                        />
                      </label>

                      <label className="ct-confirm">
                        <input
                          type="checkbox"
                          checked={confirmed}
                          onChange={event => setConfirmed(event.target.checked)}
                        />
                        I confirm that actual supporting evidence has been reviewed.
                      </label>
                    </>
                  )}

                  <div className="cw-actions">
                    <button
                      className="cw-return"
                      disabled={busy}
                      onClick={resetAction}
                    >
                      Cancel
                    </button>

                    <button
                      className="eg-primary-action"
                      disabled={busy || dirty}
                      onClick={() => void applyAction()}
                    >
                      Confirm action
                    </button>
                  </div>
                </div>
              )}

              <div className="ct-section">
                <h3>Consent audit history</h3>

                {history === null ? (
                  <p className="ct-help" role="status">
                    {busy ? 'Loading consent history…' : 'Consent history unavailable'}
                  </p>
                ) : history.results.length === 0 && (
                  <p className="ct-help">No consent history recorded</p>
                )}

                {history && history.results.length > 0 && (
                  <ol className="ct-history-list">
                    {history.results.map(item => (
                      <li className="ct-history" key={item.id}>
                        <div className="ct-history-heading">
                          <strong>{item.channel === 'WHATSAPP' ? 'WhatsApp' : 'Email'} · {statusLabel(item.action)}</strong>
                          <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString()}</time>
                        </div>
                        <small>Revision {item.revision} · Actor #{item.actor ?? '—'}</small>
                        <span>{item.destination}</span>
                        <p>{item.reason}</p>
                      </li>
                    ))}
                  </ol>
                )}

                {history && (
                  <div className="eg-pagination">
                    <button
                      disabled={busy || !history.previous}
                      onClick={() => void run(
                        () => readHistory(selected.id, historyPage - 1)
                      )}
                    >
                      Previous
                    </button>

                    <span>Page {historyPage}</span>

                    <button
                      disabled={busy || !history.next}
                      onClick={() => void run(
                        () => readHistory(selected.id, historyPage + 1)
                      )}
                    >
                      Next
                    </button>
                  </div>
                )}
              </div>
            </>
          )}
        </div>
      )}
    </section>
  )
}
