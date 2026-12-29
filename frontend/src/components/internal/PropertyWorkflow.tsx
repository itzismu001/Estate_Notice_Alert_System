import { useEffect, useState } from 'react'
import {
  ArrowLeft, Search, FileText, ShieldCheck,
  Save, Send, Plus, X, Upload, Download,
  Check, RotateCcw,
} from 'lucide-react'

import { apiRequest, ApiError } from '../../api/client'
import { PROPERTY_LIST_PATH } from '../../api/internalPortfolioPath'
import type { StaffUser } from '../../api/staffAuth'

import './CompanyWorkflow.css'
import './PropertyWorkflow.css'

const BASE = '/internal/property-drafts/'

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

type Identifier = {
  identifier_type: string
  value: string
  hissa_number: string
}

type Draft = {
  id: number
  company: number
  company_name: string
  payload: Record<string, unknown>
  status: string
  revision: number
  created_by: number
  created_by_username: string
  review_reason: string
  approved_property: number | null
}

type DocumentRow = {
  id: number
  category: string
  original_name: string
  size_bytes: number
}

type HistoryRow = {
  id: number
  actor_username: string
  action: string
  revision: number
  reason: string
  created_at: string
}

type Tab = 'new' | 'mine' | 'pending' | 'approved'

type Field = {
  key: string
  label: string
  type?: string
  choices?: string[]
}

const groups: { title: string; fields: Field[] }[] = [
  {
    title: 'Property information',
    fields: [
      { key: 'property_code', label: 'Property code' },
      { key: 'project_name', label: 'Project name' },
      {
        key: 'property_type',
        label: 'Property type',
        choices: [
          'AGRICULTURAL', 'RESIDENTIAL', 'COMMERCIAL',
          'INDUSTRIAL', 'CONVERTED', 'OTHER',
        ],
      },
      { key: 'current_owner', label: 'Current owner' },
      { key: 'previous_owner', label: 'Previous owner' },
    ],
  },
  {
    title: 'Property location',
    fields: [
      { key: 'state', label: 'State' },
      { key: 'district', label: 'District' },
      { key: 'taluk', label: 'Taluk' },
      { key: 'hobli', label: 'Hobli' },
      { key: 'village', label: 'Village' },
      { key: 'locality', label: 'Locality' },
      { key: 'address', label: 'Address' },
      { key: 'postal_code', label: 'Postal code' },
    ],
  },
  {
    title: 'Land extent and registration',
    fields: [
      { key: 'land_extent', label: 'Land extent' },
      {
        key: 'area_unit',
        label: 'Area unit',
        choices: [
          'ACRE', 'GUNTA', 'SQFT', 'SQM', 'HECTARE', 'OTHER',
        ],
      },
      { key: 'original_extent_text', label: 'Original extent text' },
      { key: 'sale_deed_number', label: 'Sale deed number' },
      { key: 'purchase_date', label: 'Purchase date', type: 'date' },
      {
        key: 'registration_date',
        label: 'Registration date',
        type: 'date',
      },
      { key: 'sub_registrar_office', label: 'Sub-registrar office' },
    ],
  },
  {
    title: 'Property boundaries',
    fields: [
      { key: 'east_boundary', label: 'East boundary' },
      { key: 'west_boundary', label: 'West boundary' },
      { key: 'north_boundary', label: 'North boundary' },
      { key: 'south_boundary', label: 'South boundary' },
      { key: 'notes', label: 'Additional notes' },
    ],
  },
]

const identifierTypes = [
  'SURVEY', 'SITE', 'PLOT', 'KHATA', 'PID',
  'ASSESSMENT', 'MUNICIPAL', 'TP', 'OTHER',
]

const documentTypes = [
  'DEED', 'RTC', 'KHATA', 'EC', 'SKETCH',
  'CONVERSION', 'MUTATION', 'TAX', 'AGREEMENT', 'OTHER',
]

function emptyIdentifier(): Identifier {
  return {
    identifier_type: 'SURVEY',
    value: '',
    hissa_number: '',
  }
}

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409) {
      return 'This registration has changed. Reopen it and try again.'
    }

    if (typeof error.data === 'string') {
      return `Request failed (${error.status}).`
    }

    return JSON.stringify(error.data)
  }

  return error instanceof Error
    ? error.message
    : 'Unable to complete the operation.'
}

async function allPages<T>(path: string): Promise<T[]> {
  const rows: T[] = []
  const separator = path.includes('?') ? '&' : '?'

  for (let page = 1; page <= 100; page++) {
    const response = await apiRequest<Page<T>>(
      `${path}${separator}page=${page}&page_size=100`
    )

    rows.push(...response.results)

    if (!response.next) return rows
  }

  throw new Error('Too many records. Narrow the selection.')
}

export default function PropertyWorkflow({
  user,
  onChanged,
  refreshKey,
}: {
  user: StaffUser
  onChanged: () => void
  refreshKey: number
}) {
  const canManage =
    user.role === 'OWNER' || user.role === 'MANAGER'

  const [tab, setTab] = useState<Tab>('mine')
  const [returnTab, setReturnTab] = useState<Tab>('mine')
  const [companies, setCompanies] = useState<Company[]>([])
  const [rows, setRows] = useState<Draft[] | null>(null)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [company, setCompany] = useState('')
  const [fields, setFields] = useState<Record<string, string>>({
    state: 'Karnataka',
    property_type: 'AGRICULTURAL',
  })
  const [identifiers, setIdentifiers] = useState<Identifier[]>([
    emptyIdentifier(),
  ])
  const [documents, setDocuments] = useState<DocumentRow[]>([])
  const [history, setHistory] = useState<HistoryRow[]>([])
  const [file, setFile] = useState<File | null>(null)
  const [fileKey, setFileKey] = useState(0)
  const [category, setCategory] = useState('DEED')
  const [reference, setReference] = useState('')
  const [documentDate, setDocumentDate] = useState('')
  const [reason, setReason] = useState('')
  const [monitoring, setMonitoring] = useState('')
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [search, setSearch] = useState('')
  const [listVersion, setListVersion] = useState(0)

  const editable = !draft || (
    draft.created_by === user.id &&
    ['DRAFT', 'RETURNED'].includes(draft.status)
  )

  useEffect(() => {
    let active = true

    allPages<Company>('/internal/companies/')
      .then(data => {
        if (active) {
          setCompanies(
            data.filter(item => item.status === 'ACTIVE')
          )
        }
      })
      .catch(error => {
        if (active) setError(errorMessage(error))
      })

    return () => { active = false }
  }, [refreshKey])

  useEffect(() => {
    let active = true

    if (tab !== 'new') {
      const query = tab === 'mine'
        ? '?mine=1'
        : tab === 'pending'
          ? '?status=SUBMITTED'
          : '?status=APPROVED'

      allPages<Draft>(BASE + query)
        .then(data => {
          if (active) setRows(data)
        })
        .catch(error => {
          if (active) setError(errorMessage(error))
        })
    }

    return () => { active = false }
  }, [tab, listVersion, refreshKey])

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

  function updateField(key: string, value: string) {
    setFields(previous => ({ ...previous, [key]: value }))
    setDirty(true)
  }

  function changeTab(next: Tab) {
    if (
      dirty &&
      !window.confirm('Discard unsaved property changes?')
    ) return

    if (next === tab) setListVersion(value => value + 1)
    if (next !== tab) setSearch('')
    if (next === 'new') setReturnTab(tab)
    setTab(next)
    setDraft(null)
    setRows(null)
    setDocuments([])
    setHistory([])
    setCompany('')
    setFields({
      state: 'Karnataka',
      property_type: 'AGRICULTURAL',
    })
    setIdentifiers([emptyIdentifier()])
    setReason('')
    setFile(null)
    setReference('')
    setDocumentDate('')
    setMonitoring('')
    setDirty(false)
    setError('')
    setMessage('')
  }

  async function loadRelated(current: Draft) {
    const path = `${BASE}${current.id}/`

    const [docs, audit] = await Promise.all([
      allPages<DocumentRow>(`${path}documents/`),
      allPages<HistoryRow>(`${path}history/`),
    ])

    setDocuments(docs)
    setHistory(audit)

    if (current.approved_property && canManage) {
      const record = await apiRequest<{
        monitoring_status: string
      }>(
        `${PROPERTY_LIST_PATH}${current.approved_property}/`
      )

      setMonitoring(record.monitoring_status)
    } else {
      setMonitoring('')
    }
  }

  async function openDraft(id: number) {
    if (
      dirty &&
      !window.confirm('Discard unsaved property changes?')
    ) return

    await run(async () => {
      const data = await apiRequest<Draft>(`${BASE}${id}/`)

      const values: Record<string, string> = {}

      for (const group of groups) {
        for (const field of group.fields) {
          values[field.key] = String(
            data.payload[field.key] ?? ''
          )
        }
      }

      setDraft(data)
      setCompany(String(data.company))
      setFields(values)
      setIdentifiers(
        Array.isArray(data.payload.identifiers)
          ? data.payload.identifiers.map(row => ({
              identifier_type: String(row.identifier_type ?? 'SURVEY'),
              value: String(row.value ?? ''),
              hissa_number: String(row.hissa_number ?? ''),
            }))
          : []
      )

      setReason('')
      setFile(null)
      setFileKey(previous => previous + 1)
      setDocuments([])
      setHistory([])
      setDirty(false)

      await loadRelated(data)
    })
  }

  function buildPayload() {
    const payload: Record<string, unknown> = {}

    for (const group of groups) {
      for (const field of group.fields) {
        const value = fields[field.key] ?? ''

        payload[field.key] = (
          field.type === 'date' || field.key === 'land_extent'
        )
          ? value || null
          : value
      }
    }

    payload.identifiers = identifiers
      .filter(row => row.value.trim())
      .map(row => ({
        ...row,
        value: row.value.trim(),
        hissa_number: row.identifier_type === 'SURVEY'
          ? row.hissa_number.trim()
          : '',
      }))

    return payload
  }

  async function save() {
    if (!company) {
      setError('Select an active company.')
      return
    }

    await run(async () => {
      const payload = buildPayload()

      const data = await apiRequest<Draft>(
        draft ? `${BASE}${draft.id}/` : BASE,
        {
          method: draft ? 'PATCH' : 'POST',
          body: JSON.stringify(
            draft
              ? {
                  expected_revision: draft.revision,
                  payload,
                }
              : {
                  company_id: Number(company),
                  payload,
                }
          ),
        }
      )

      setDraft(data)
      setDirty(false)
      setMessage('Property draft saved.')
      setListVersion(previous => previous + 1)

      await loadRelated(data)
    })
  }

  async function submit() {
    if (!draft || dirty) return

    await run(async () => {
      const data = await apiRequest<Draft>(
        `${BASE}${draft.id}/submit/`,
        {
          method: 'POST',
          body: JSON.stringify({
            expected_revision: draft.revision,
          }),
        }
      )

      setDraft(data)
      setMessage('Property submitted for approval.')
      setListVersion(previous => previous + 1)

      await loadRelated(data)
    })
  }

  async function uploadDocument() {
    if (!draft || !file) return

    if (file.size > 10 * 1024 * 1024) {
      setError('Maximum document size is 10 MiB.')
      return
    }

    await run(async () => {
      const form = new FormData()

      form.append('upload', file)
      form.append('category', category)
      form.append('reference', reference)
      form.append(
        'expected_revision',
        String(draft.revision)
      )

      if (documentDate) {
        form.append('document_date', documentDate)
      }

      const result = await apiRequest<{
        draft: Draft
        document: DocumentRow
      }>(
        `${BASE}${draft.id}/documents/`,
        {
          method: 'POST',
          body: form,
        }
      )

      setDraft(result.draft)
      setFile(null)
      setReference('')
      setDocumentDate('')
      setFileKey(previous => previous + 1)
      setMessage('Supporting document uploaded.')

      await loadRelated(result.draft)
    })
  }

  async function removeDocument(id: number) {
    if (!draft) return

    const note = window.prompt(
      'Enter the reason for removing this document.'
    )

    if (!note?.trim()) return

    await run(async () => {
      const data = await apiRequest<Draft>(
        `${BASE}${draft.id}/documents/${id}/remove/`,
        {
          method: 'POST',
          body: JSON.stringify({
            expected_revision: draft.revision,
            reason: note.trim(),
          }),
        }
      )

      setDraft(data)
      setMessage('Document removed from the active draft.')

      await loadRelated(data)
    })
  }

  async function review(
    decision: 'APPROVED' | 'RETURNED' | 'REJECTED'
  ) {
    if (!draft) return

    if (!reason.trim()) {
      setError('Enter review comments before continuing.')
      return
    }

    if (!window.confirm(`Confirm ${decision.toLowerCase()}?`)) {
      return
    }

    await run(async () => {
      const data = await apiRequest<Draft>(
        `${BASE}${draft.id}/review/`,
        {
          method: 'POST',
          body: JSON.stringify({
            decision,
            expected_revision: draft.revision,
            reason: reason.trim(),
          }),
        }
      )

      setDraft(data)
      setReason('')
      setMessage(`Property registration ${decision.toLowerCase()}.`)
      setListVersion(previous => previous + 1)

      if (decision === 'APPROVED') onChanged()

      await loadRelated(data)
    })
  }

  async function changeMonitoring(action: 'activate' | 'pause') {
    if (!draft?.approved_property) return

    if (!window.confirm(
      `Confirm ${action} property monitoring?`
    )) return

    await run(async () => {
      const result = await apiRequest<{
        monitoring_status: string
      }>(
        `${PROPERTY_LIST_PATH}${draft.approved_property}/${action}/`,
        { method: 'POST' }
      )

      setMonitoring(result.monitoring_status)
      setMessage(`Monitoring status: ${result.monitoring_status}`)
      onChanged()
    })
  }

  const showDetails = tab === 'new' || draft !== null

  const term = search.trim().toLowerCase()
  const visibleRows = term ? (rows ?? []).filter(row =>
    [row.payload.project_name, row.payload.property_code, row.company_name,
      row.payload.village, row.payload.locality, row.payload.district]
      .some(value => String(value ?? '').toLowerCase().includes(term))
  ) : (rows ?? [])

  return (
    <section className="eg-panel cw-workflow pw-workflow">
      <div className="pw-nav">
        {showDetails ? (
          <button type="button" className="cw-link" disabled={busy}
            onClick={() => changeTab(tab === 'new' ? returnTab : tab)}>
            <ArrowLeft size={16} aria-hidden="true" /> Back to registrations
          </button>
        ) : (
          <>
            <div className="pw-views" role="group" aria-label="Registration list">
              <button disabled={busy} aria-pressed={tab === 'mine'}
                onClick={() => changeTab('mine')}>My registrations</button>
              {canManage && (
                <>
                  <button disabled={busy} aria-pressed={tab === 'pending'}
                    onClick={() => changeTab('pending')}>Pending approval</button>
                  <button disabled={busy} aria-pressed={tab === 'approved'}
                    onClick={() => changeTab('approved')}>Approved</button>
                </>
              )}
            </div>
            <button className="eg-primary-action" disabled={busy}
              onClick={() => changeTab('new')}>
              <Plus size={17} aria-hidden="true" /> Register property
            </button>
          </>
        )}
      </div>

      {error && (
        <div className="eg-error" role="alert">{error}</div>
      )}

      {message && (
        <div className="cw-success" role="status">{message}</div>
      )}

      {!showDetails && (
        <div className="cw-body">
          <div className="pw-tools">
            <label className="pw-search">
              <Search size={17} aria-hidden="true" />
              <input type="search" aria-label="Search by property, code, company or location"
                placeholder="Property, code, company or location"
                value={search} onChange={event => setSearch(event.target.value)} />
            </label>
            <span role="status">
              {rows ? `${visibleRows.length} ${visibleRows.length === 1 ? "registration" : "registrations"}` : null}
            </span>
          </div>

          {rows === null ? (
            <div role="status">{error ? "Registration list unavailable." : "Loading registrations…" }</div>
          ) : visibleRows.length === 0 ? (
            <div className="eg-empty">
              {term ? (
                <>No matching registrations.{' '}
                  <button className="cw-link" onClick={() => setSearch('')}>Clear search</button>
                </>
              ) : tab === 'pending' ? 'No registrations awaiting approval.'
                : tab === 'approved' ? 'No approved registrations yet.'
                  : 'You have no property registrations yet.'}
            </div>
          ) : (
            <div className="eg-table-scroll">
              <table className="eg-table" aria-label="Property registrations">
                <thead>
                  <tr>
                    <th>Property</th>
                    <th>Company</th>
                    <th>Created by</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleRows.map(row => (
                    <tr key={row.id}>
                      <td>
                        <strong>{String(row.payload.project_name || row.payload.property_code || `Registration #${row.id}`)}</strong>
                        <small>{[row.payload.project_name && row.payload.property_code,
                          row.payload.village || row.payload.locality, row.payload.district]
                          .filter(Boolean).join(' · ')}</small>
                      </td>
                      <td>{row.company_name}</td>
                      <td>{row.created_by_username}</td>
                      <td>
                        <span className={`cw-status ${row.status.replaceAll('_', ' ')}`}>
                          {row.status.replaceAll('_', ' ')}
                        </span>
                      </td>
                      <td>
                        <button
                          className="cw-link"
                          disabled={busy}
                          aria-label={`Open registration ${row.id} for ${row.company_name}`}
                          onClick={() => void openDraft(row.id)}
                        >
                          Open
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {showDetails && (
        <div className="cw-body">
          <div className="cw-heading">
            <h2>{draft ? String(draft.payload.project_name || draft.payload.property_code || 'Registration details') : 'Register property'}</h2>

            {draft && (
              <span className={`cw-status ${draft.status}`}>
                {draft.status} · Revision {draft.revision}
              </span>
            )}
          </div>

          {draft?.review_reason && (
            <div className="cw-returned">{draft.review_reason}</div>
          )}

          <fieldset disabled={busy || !editable}>
            <label className="pw-field">
              <span>Registered company</span>

              {draft ? (
                <input value={draft.company_name} readOnly />
              ) : (
                <select
                  value={company}
                  onChange={event => {
                    setCompany(event.target.value)
                    setDirty(true)
                  }}
                >
                  <option value="">Select approved company</option>

                  {companies.map(item => (
                    <option key={item.id} value={item.id}>
                      {item.company_code} — {item.name}
                    </option>
                  ))}
                </select>
              )}
            </label>

            {groups.map(group => (
              <div className="pw-section" key={group.title}>
                <h3>{group.title}</h3>

                <div className="pw-grid">
                  {group.fields.map(field => (
                    <label className="pw-field" key={field.key}>
                      <span>{field.label}</span>

                      {field.choices ? (
                        <select
                          value={fields[field.key] ?? ''}
                          onChange={event => updateField(
                            field.key, event.target.value
                          )}
                        >
                          <option value="">Select</option>

                          {field.choices.map(choice => (
                            <option key={choice} value={choice}>
                              {choice.replaceAll('_', ' ')}
                            </option>
                          ))}
                        </select>
                      ) : (
                        <input
                          type={field.type ?? 'text'}
                          value={fields[field.key] ?? ''}
                          onChange={event => updateField(
                            field.key, event.target.value
                          )}
                        />
                      )}
                    </label>
                  ))}
                </div>
              </div>
            ))}

            <div className="pw-section">
              <h3>Property identifiers</h3>

              {identifiers.map((row, index) => (
                <div className="pw-identifier" key={index}>
                  <select
                    aria-label="Identifier type"
                    value={row.identifier_type}
                    onChange={event => {
                      setIdentifiers(previous => previous.map(
                        (item, i) => i === index
                          ? {
                              ...item,
                              identifier_type: event.target.value,
                              hissa_number: '',
                            }
                          : item
                      ))
                      setDirty(true)
                    }}
                  >
                    {identifierTypes.map(type => (
                      <option key={type}>{type}</option>
                    ))}
                  </select>

                  <input
                    aria-label="Identifier number"
                    placeholder="Identifier number"
                    value={row.value}
                    onChange={event => {
                      setIdentifiers(previous => previous.map(
                        (item, i) => i === index
                          ? { ...item, value: event.target.value }
                          : item
                      ))
                      setDirty(true)
                    }}
                  />

                  <input
                    aria-label="Hissa number"
                    placeholder="Hissa number"
                    disabled={row.identifier_type !== 'SURVEY'}
                    value={row.hissa_number}
                    onChange={event => {
                      setIdentifiers(previous => previous.map(
                        (item, i) => i === index
                          ? {
                              ...item,
                              hissa_number: event.target.value,
                            }
                          : item
                      ))
                      setDirty(true)
                    }}
                  />

                  {editable && (
                    <button
                      className="cw-link"
                      aria-label="Remove identifier"
                      onClick={() => {
                        setIdentifiers(previous =>
                          previous.filter((_, i) => i !== index)
                        )
                        setDirty(true)
                      }}
                    >
                      <X size={18} />
                    </button>
                  )}
                </div>
              ))}

              {editable && (
                <button
                  className="cw-link"
                  disabled={identifiers.length >= 100}
                  onClick={() => {
                    setIdentifiers(previous => [
                      ...previous, emptyIdentifier(),
                    ])
                    setDirty(true)
                  }}
                >
                  <Plus size={16} /> Add identifier
                </button>
              )}
            </div>
          </fieldset>

          {editable && (
            <div className="cw-actions">
              <button
                className="eg-primary-action pw-save"
                disabled={busy || !company}
                onClick={() => void save()}
              >
                <Save size={17} /> Save draft
              </button>

              <button
                className="eg-primary-action"
                disabled={busy || !draft || dirty}
                onClick={() => void submit()}
              >
                <Send size={17} /> Submit for approval
              </button>
            </div>
          )}

          <div className="pw-section">
            <h3>Supporting documents</h3>

            {!draft && (
              <p className="pw-help">
                Save the property draft before uploading documents.
              </p>
            )}

            {draft && editable && (
              <fieldset disabled={busy}>
                <div className="pw-grid">
                  <label className="pw-field">
                    <span>Document category</span>
                    <select
                      value={category}
                      onChange={event => setCategory(event.target.value)}
                    >
                      {documentTypes.map(type => (
                        <option key={type}>{type}</option>
                      ))}
                    </select>
                  </label>

                  <label className="pw-field">
                    <span>Reference number</span>
                    <input
                      value={reference}
                      onChange={event => setReference(event.target.value)}
                    />
                  </label>

                  <label className="pw-field">
                    <span>Document date</span>
                    <input
                      type="date"
                      value={documentDate}
                      onChange={event => setDocumentDate(event.target.value)}
                    />
                  </label>
                </div>

                <label className="pw-upload">
                  <Upload size={24} />
                  <strong>Choose supporting document</strong>
                  <small>PDF, JPG or PNG · Maximum 10 MiB</small>
                  <input
                    key={fileKey}
                    type="file"
                    accept=".pdf,.png,.jpg,.jpeg"
                    onChange={event =>
                      setFile(event.target.files?.[0] ?? null)
                    }
                  />
                </label>

                <div className="cw-actions">
                  <button
                    className="eg-primary-action"
                    disabled={!file || busy}
                    onClick={() => void uploadDocument()}
                  >
                    <Upload size={17} /> Upload document
                  </button>
                </div>
              </fieldset>
            )}

            {draft && documents.length === 0 && (
              <p className="pw-help">No supporting documents uploaded.</p>
            )}

            {documents.map(document => (
              <div className="pw-document" key={document.id}>
                <FileText size={21} />
                <div>
                  <strong>{document.original_name}</strong>
                  <small>
                    {document.category} ·
                    {' '}{Math.ceil(document.size_bytes / 1024)} KB
                  </small>
                </div>

                <a
                  href={`/api/v1${BASE}${draft?.id}/documents/${document.id}/download/`}
                  target="_blank"
                  rel="noreferrer"
                  title="Download document"
                >
                  <Download size={18} />
                </a>

                {editable && (
                  <button
                    className="cw-link"
                    disabled={busy}
                    aria-label="Remove document"
                    onClick={() => void removeDocument(document.id)}
                  >
                    <X size={18} />
                  </button>
                )}
              </div>
            ))}
          </div>

          {canManage &&
            draft?.status === 'SUBMITTED' &&
            draft.created_by !== user.id && (
              <div className="pw-section">
                <h3>Manager review</h3>

                <label className="cw-reason">
                  Review comments
                  <textarea
                    value={reason}
                    onChange={event => setReason(event.target.value)}
                    placeholder="Enter the reason for your decision"
                  />
                </label>

                <div className="cw-actions">
                  <button
                    className="cw-reject"
                    disabled={busy}
                    onClick={() => void review('REJECTED')}
                  >
                    <X size={17} /> Reject
                  </button>

                  <button
                    className="cw-return"
                    disabled={busy}
                    onClick={() => void review('RETURNED')}
                  >
                    <RotateCcw size={17} /> Return for correction
                  </button>

                  <button
                    className="eg-primary-action"
                    disabled={busy}
                    onClick={() => void review('APPROVED')}
                  >
                    <Check size={17} /> Approve property
                  </button>
                </div>
              </div>
          )}

          {canManage && draft?.approved_property && (
            <div className="pw-section">
              <h3>Property monitoring</h3>

              <div className="cw-heading">
                <span className={`cw-status ${monitoring}`}>
                  {monitoring || 'Loading status'}
                </span>

                {['DRAFT', 'PAUSED', 'ACTIVE'].includes(monitoring) && (
                  <button
                    className="eg-primary-action"
                    disabled={busy}
                    onClick={() => void changeMonitoring(
                      monitoring === 'ACTIVE' ? 'pause' : 'activate'
                    )}
                  >
                    <ShieldCheck size={17} />
                    {monitoring === 'ACTIVE'
                      ? 'Pause monitoring'
                      : 'Activate monitoring'}
                  </button>
                )}
              </div>
            </div>
          )}

          {draft && (
            <div className="pw-section">
              <h3>Registration audit history</h3>

              {history.map(item => (
                <div className="pw-history" key={item.id}>
                  <strong>
                    {item.action.replaceAll('_', ' ')}
                  </strong>
                  <span>
                    {item.actor_username} · Revision {item.revision}
                  </span>
                  <small>
                    {new Date(item.created_at).toLocaleString()}
                  </small>
                  {item.reason && <p>{item.reason}</p>}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  )
}
