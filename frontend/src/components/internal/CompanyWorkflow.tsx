import { useEffect, useState } from 'react'

import {
  FilePlus2,
  FileText,
  ClipboardCheck,
  RefreshCw,
  Check,
  RotateCcw,
  X,
  Send,
  Save,
} from 'lucide-react'

import { apiRequest, ApiError } from '../../api/client'

import './CompanyWorkflow.css'

type Draft = {
  id: number
  payload: Record<string, string>
  status: string
  revision: number
  created_by: number
  created_by_username: string
  reviewed_by_username: string | null
  review_reason: string
  created_at: string
}

type DraftPage = {
  count: number
  results: Draft[]
  next: string | null
  previous: string | null
}

type Tab = 'create' | 'mine' | 'pending'

const BASE = '/internal/company-drafts/'

const fields = [
  ['company_code', 'Company code'],
  ['name', 'Company name'],
  ['registration_number', 'Registration number'],
  ['contact_person', 'Contact person'],
  ['email', 'Email address'],
  ['phone', 'Phone number'],
  ['address', 'Office address'],
  ['city', 'City'],
  ['state', 'State'],
  ['postal_code', 'Postal code'],
  ['notes', 'Notes'],
] as const

function errorMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409) {
      return 'This registration has changed. Refresh before continuing.'
    }

    if (error.status === 403) {
      return 'You do not have permission for this operation.'
    }

    if (error.data && typeof error.data === 'object') {
      return Object.entries(error.data)
        .map(([key, value]) => `${key}: ${String(value)}`)
        .join(' · ')
    }
  }

  return 'Unable to complete the request. Please try again.'
}

export default function CompanyWorkflow({
  canManage,
  onChanged,
}: {
  canManage: boolean
  onChanged: () => void
}) {
  const [tab, setTab] = useState<Tab>('mine')
  const [drafts, setDrafts] = useState<DraftPage | null>(null)
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState<Draft | null>(null)
  const [review, setReview] = useState<Draft | null>(null)
  const [form, setForm] = useState<Record<string, string>>({})
  const [reason, setReason] = useState('')
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [refresh, setRefresh] = useState(0)

  useEffect(() => {
    if (tab === 'create') return

    let active = true

    const filter = tab === 'pending'
      ? 'status=SUBMITTED'
      : 'mine=1'

    apiRequest<DraftPage>(`${BASE}?${filter}&page=${page}`)
      .then(data => {
        if (active) setDrafts(data)
      })
      .catch(err => {
        if (active) setError(errorMessage(err))
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [tab, page, refresh])

  function switchTab(next: Tab) {
    setTab(next)
    setPage(1)
    setEditing(null)
    setReview(null)
    setForm({})
    setReason('')
    setError('')
    setMessage('')
    setDrafts(null)
    setLoading(next !== 'create')
    setRefresh(value => value + 1)
  }

  function editDraft(draft: Draft) {
    switchTab('create')
    setEditing(draft)
    setForm({ ...draft.payload })
  }

  async function saveDraft(submit: boolean) {
    if (busy) return

    setBusy(true)
    setError('')
    setMessage('')

    try {
      const payload = Object.fromEntries(
        Object.entries(form).map(
          ([key, value]) => [key, value.trim()]
        )
      )

      const saved = await apiRequest<Draft>(
        editing ? `${BASE}${editing.id}/` : BASE,
        {
          method: editing ? 'PATCH' : 'POST',
          body: JSON.stringify({
            payload,
            ...(editing
              ? { expected_revision: editing.revision }
              : {}),
          }),
        }
      )

      setEditing(saved)

      if (submit) {
        await apiRequest<Draft>(
          `${BASE}${saved.id}/actions/`,
          {
            method: 'POST',
            body: JSON.stringify({
              action: 'SUBMITTED',
              expected_revision: saved.revision,
            }),
          }
        )
      }

      switchTab('mine')

      setMessage(
        submit
          ? 'Registration submitted for manager approval.'
          : 'Draft saved successfully.'
      )
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  async function decide(
    action: 'APPROVED' | 'RETURNED' | 'REJECTED'
  ) {
    if (!review || !canManage || busy) return

    if (!reason.trim()) {
      setError('Enter a reason for your decision.')
      return
    }

    if (!window.confirm(
      `Confirm ${action.toLowerCase()} decision for ${review.payload.name}?`
    )) return

    setBusy(true)
    setError('')

    try {
      await apiRequest<Draft>(
        `${BASE}${review.id}/actions/`,
        {
          method: 'POST',
          body: JSON.stringify({
            action,
            expected_revision: review.revision,
            reason: reason.trim(),
          }),
        }
      )

      switchTab('pending')

      if (action === 'APPROVED') {
        onChanged()
      } else {
        setMessage('Review decision recorded.')
      }
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  function changePage(next: number) {
    setDrafts(null)
    setLoading(true)
    setPage(next)
    setError('')
  }

  return (
    <section className="eg-panel cw-workflow">

      <div className="cw-tabs">
        <button
          className={tab === 'create' ? 'selected' : ''}
          disabled={busy}
          onClick={() => switchTab('create')}
        >
          <FilePlus2 size={18} />
          New registration
        </button>

        <button
          className={tab === 'mine' ? 'selected' : ''}
          disabled={busy}
          onClick={() => switchTab('mine')}
        >
          <FileText size={18} />
          My drafts
        </button>

        {canManage && (
          <button
            className={tab === 'pending' ? 'selected' : ''}
            disabled={busy}
            onClick={() => switchTab('pending')}
          >
            <ClipboardCheck size={18} />
            Pending approvals
          </button>
        )}
      </div>

      {error && (
        <div className="eg-error" role="alert">{error}</div>
      )}

      {message && (
        <div className="cw-success" role="status">{message}</div>
      )}

      {tab === 'create' && (
        <div className="cw-body">
          <h2>
            {editing ? 'Edit registration draft' : 'New company registration'}
          </h2>

          {editing?.review_reason && (
            <div className="cw-returned">
              Manager feedback: {editing.review_reason}
            </div>
          )}

          <div className="eg-form-grid">
            {fields.map(([key, label]) => (
              <label
                key={key}
                className={
                  key === 'notes' ? 'eg-full-field' : ''
                }
              >
                {label}

                {key === 'notes' ? (
                  <textarea
                    disabled={busy}
                    value={form[key] ?? ''}
                    onChange={event =>
                      setForm({
                        ...form,
                        [key]: event.target.value,
                      })
                    }
                  />
                ) : (
                  <input
                    type={key === 'email' ? 'email' : 'text'}
                    disabled={busy}
                    value={form[key] ?? ''}
                    onChange={event =>
                      setForm({
                        ...form,
                        [key]: event.target.value,
                      })
                    }
                  />
                )}
              </label>
            ))}
          </div>

          <div className="cw-actions">
            <button
              className="eg-secondary-action"
              disabled={busy}
              onClick={() => void saveDraft(false)}
            >
              <Save size={17} />
              Save draft
            </button>

            <button
              className="eg-primary-action"
              disabled={busy}
              onClick={() => void saveDraft(true)}
            >
              <Send size={17} />
              Submit for approval
            </button>
          </div>
        </div>
      )}

      {tab !== 'create' && (
        <>
          <div className="eg-panel-heading">
            <h2>
              {tab === 'mine'
                ? 'My registrations'
                : 'Awaiting manager review'}
            </h2>

            <button
              disabled={busy}
              onClick={() => switchTab(tab)}
            >
              <RefreshCw size={18} />
              Refresh
            </button>
          </div>

          {loading && (
            <div className="eg-loading">Loading registrations…</div>
          )}

          {!loading && drafts && (
            <>
              {drafts.results.length === 0 ? (
                <div className="eg-empty">
                  {tab === 'mine'
                    ? 'You have no registration drafts.'
                    : 'No registrations are awaiting approval.'}
                </div>
              ) : (
                <div className="eg-table-scroll">
                  <table className="eg-table">
                    <thead>
                      <tr>
                        <th>Company</th>
                        <th>Code</th>
                        <th>Prepared by</th>
                        <th>Status</th>
                        <th>Action</th>
                      </tr>
                    </thead>

                    <tbody>
                      {drafts.results.map(draft => (
                        <tr key={draft.id}>
                          <td>{draft.payload.name || 'Untitled draft'}</td>
                          <td>{draft.payload.company_code || '—'}</td>
                          <td>{draft.created_by_username}</td>

                          <td>
                            <span className={`cw-status ${draft.status}`}>
                              {draft.status}
                            </span>
                          </td>

                          <td>
                            {tab === 'mine' &&
                            ['DRAFT', 'RETURNED'].includes(draft.status) ? (
                              <button
                                className="cw-link"
                                disabled={busy}
                                onClick={() => editDraft(draft)}
                              >
                                Edit
                              </button>
                            ) : (
                              <button
                                className="cw-link"
                                disabled={busy}
                                onClick={() => {
                                  setReview(draft)
                                  setReason('')
                                  setError('')
                                }}
                              >
                                {tab === 'pending' ? 'Review' : 'View'}
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {(drafts.next || drafts.previous) && (
                <div className="eg-pagination">
                  <button
                    disabled={!drafts.previous || busy}
                    onClick={() => changePage(page - 1)}
                  >
                    Previous
                  </button>

                  <span>Page {page}</span>

                  <button
                    disabled={!drafts.next || busy}
                    onClick={() => changePage(page + 1)}
                  >
                    Next
                  </button>
                </div>
              )}
            </>
          )}
        </>
      )}

      {review && (
        <div className="cw-body">
          <div className="cw-heading">
            <h2>Registration details</h2>

            <button
              className="eg-icon-action"
              aria-label="Close registration details"
              disabled={busy}
              onClick={() => setReview(null)}
            >
              <X size={18} />
            </button>
          </div>

          <div className="cw-details">
            {fields.map(([key, label]) => (
              <div key={key}>
                <span>{label}</span>
                <strong>{review.payload[key] || '—'}</strong>
              </div>
            ))}
          </div>

          {review.review_reason && (
            <div className="cw-returned">
              Review reason: {review.review_reason}
            </div>
          )}

          {canManage &&
            tab === 'pending' &&
            review.status === 'SUBMITTED' && (
              <>
                <label className="cw-reason">
                  Review comments
                  <textarea
                    value={reason}
                    maxLength={2000}
                    disabled={busy}
                    placeholder="Enter the reason for your decision"
                    onChange={event => setReason(event.target.value)}
                  />
                </label>

                <div className="cw-actions">
                  <button
                    className="cw-reject"
                    disabled={busy}
                    onClick={() => void decide('REJECTED')}
                  >
                    <X size={17} />
                    Reject
                  </button>

                  <button
                    className="cw-return"
                    disabled={busy}
                    onClick={() => void decide('RETURNED')}
                  >
                    <RotateCcw size={17} />
                    Return for correction
                  </button>

                  <button
                    className="eg-primary-action"
                    disabled={busy}
                    onClick={() => void decide('APPROVED')}
                  >
                    <Check size={17} />
                    Approve company
                  </button>
                </div>
              </>
            )}
        </div>
      )}
    </section>
  )
}
