import { useEffect, useState } from 'react'
import {
  CheckCircle2,
  RefreshCw,
  RotateCcw,
} from 'lucide-react'

import { apiRequest, ApiError } from '../../api/client'

import './ScheduleAssociations.css'

type Entity = {
  id: number
  entity_type: string
  value: string
  confidence: string
  source_text: string
}

type Review = {
  id: number
  decision: string
  assignments: [number, string][]
  reason: string
  reviewer_username: string
}

type Snapshot = {
  notice_id: number
  notice_status: string
  can_review: boolean
  digest: string | null
  revision: number
  current_associations: [number, string][]
  latest_review: Review | null
  entities: Entity[]
}

export default function ScheduleAssociations({
  noticeId,
}: {
  noticeId: number
}) {
  const endpoint = `/internal/notices/${noticeId}/schedule-associations/`

  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [assignments, setAssignments] = useState<Record<number, string>>({})
  const [ownersChecked, setOwnersChecked] = useState<number[]>([])
  const [reason, setReason] = useState('')
  const [confirm, setConfirm] = useState(false)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [revision, setRevision] = useState(0)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    apiRequest<Snapshot>(endpoint, {
      signal: controller.signal,
    })
      .then(data => {

        setSnapshot(data)

        setAssignments(
          Object.fromEntries(data.current_associations),
        )

        setOwnersChecked([])
        setConfirm(false)
        setError('')
      })
      .catch(error => {
        if (!controller.signal.aborted) {
          setError(
            error instanceof ApiError
              ? JSON.stringify(error.data)
              : 'Unable to load schedule associations.',
          )
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false)
      })

    return () => controller.abort()
  }, [endpoint, revision])

  function refresh() {
    setLoading(true)
    setConfirm(false)
    setRevision(value => value + 1)
  }

  const editable =
    snapshot?.can_review === true &&
    snapshot.notice_status === 'APPROVED'

  const ownerRows =
    snapshot?.entities.filter(
      entity => entity.entity_type === 'OWNER',
    ) ?? []

  const allOwnersChecked = ownerRows.every(
    entity => ownersChecked.includes(entity.id),
  )

  const allAssigned =
    !!snapshot?.entities.length &&
    snapshot.entities.every(
      entity => !!assignments[entity.id]?.trim(),
    )

  async function submit(decision: 'VERIFIED' | 'REVOKED') {
    if (
      !snapshot ||
      !snapshot.can_review ||
      !snapshot.digest ||
      !confirm ||
      !reason.trim() ||
      busy ||
      loading
    ) return

    if (
      decision === 'VERIFIED' &&
      (!editable || !allAssigned || !allOwnersChecked)
    ) return

    if (decision === 'REVOKED' && snapshot.latest_review?.decision !== 'VERIFIED') {
      return
    }

    setBusy(true)
    setError('')
    setMessage('')

    try {

      await apiRequest(endpoint, {
        method: 'POST',
        body: JSON.stringify({
          decision,
          expected_digest: snapshot.digest,
          expected_revision: snapshot.revision,

          assignments: decision === 'VERIFIED'
            ? snapshot.entities.map(entity => ({
                entity_id: entity.id,
                schedule_key: assignments[entity.id].trim(),
              }))
            : [],

          reviewed_owner_ids: decision === 'VERIFIED'
            ? ownersChecked
            : [],

          reason: reason.trim(),
          confirm,
        }),
      })

      setMessage(
        decision === 'VERIFIED'
          ? 'Property schedule associations verified.'
          : 'Property schedule associations revoked.',
      )

      setReason('')
      refresh()

    } catch (error) {

      setError(
        error instanceof ApiError
          ? JSON.stringify(error.data)
          : 'Unable to save association review.',
      )

    } finally {
      setBusy(false)
    }
  }

  const current = !!snapshot?.current_associations.length

  const stale =
    snapshot?.latest_review?.decision === 'VERIFIED' &&
    !current

  return (
    <div className="sa-panel">

      <div className="sa-header">
        <div>
          <h3>Property schedule associations</h3>
          <span className={`sa-status ${current ? 'sa-verified' : ''}`}>
            {current
              ? 'VERIFIED'
              : stale
                ? 'REVERIFICATION REQUIRED'
                : snapshot?.latest_review?.decision === 'REVOKED'
                  ? 'REVOKED'
                  : 'NOT VERIFIED'}
          </span>
        </div>

        <button
          className="sa-button"
          onClick={refresh}
          disabled={busy || loading}
        >
          <RefreshCw size={16} /> Refresh
        </button>
      </div>

      {error && <div className="sa-error">{error}</div>}

      {message && (
        <div className="sa-success">{message}</div>
      )}

      {loading ? (
        <p>Loading schedule associations…</p>
      ) : snapshot ? (
        <>
          <p className="sa-description">
            Assign entities belonging to the same property to the same schedule.
            Verification confirms their grouping, not property ownership or a match.
          </p>

          {snapshot.notice_status !== 'APPROVED' && (
            <div className="sa-warning">
              The notice must be approved before verifying new associations.
            </div>
          )}

          {stale && (
            <div className="sa-warning">
              Previous associations are no longer current. Inspect the source evidence again.
            </div>
          )}

          {snapshot.entities.length ? (
            <div className="eg-table-scroll">

              <table className="eg-table sa-table">
                <thead>
                  <tr>
                    <th>Entity</th>
                    <th>Extracted value</th>
                    <th>Confidence</th>
                    <th>Source evidence</th>
                    <th>Property schedule</th>
                  </tr>
                </thead>

                <tbody>
                  {snapshot.entities.map(entity => (
                    <tr key={entity.id}>

                      <td>{entity.entity_type.replaceAll('_', ' ')}</td>

                      <td><strong>{entity.value}</strong></td>

                      <td>{entity.confidence}</td>

                      <td>
                        <details>
                          <summary>View source</summary>
                          <p className="sa-source">{entity.source_text}</p>
                        </details>

                        {editable && entity.entity_type === 'OWNER' && (
                          <label className="sa-check">
                            <input
                              type="checkbox"
                              checked={ownersChecked.includes(entity.id)}
                              disabled={busy}
                              onChange={event => {
                                const checked = event.target.checked

                                setOwnersChecked(previous =>
                                  checked
                                    ? [...previous, entity.id]
                                    : previous.filter(id => id !== entity.id)
                                )

                                setConfirm(false)
                              }}
                            />
                            Owner reference checked
                          </label>
                        )}
                      </td>

                      <td>
                        {editable ? (
                          <input
                            className="sa-input"
                            aria-label={`Schedule for entity ${entity.id}`}
                            placeholder="e.g. SCHEDULE-A"
                            maxLength={64}
                            value={assignments[entity.id] ?? ''}
                            disabled={busy}
                            onChange={event => {
                              setAssignments(previous => ({
                                ...previous,
                                [entity.id]: event.target.value,
                              }))

                              setConfirm(false)
                            }}
                          />
                        ) : (
                          assignments[entity.id] || 'Unassigned'
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <p>No extracted entities available.</p>}

          {snapshot.latest_review && (
            <div className="sa-latest">
              <strong>Latest association review</strong>
              <p>
                {snapshot.latest_review.decision}
                {' · '}
                {snapshot.latest_review.reviewer_username}
              </p>
              <p>{snapshot.latest_review.reason}</p>
            </div>
          )}

          {snapshot.can_review && (
            editable || snapshot.latest_review?.decision === 'VERIFIED'
          ) && (
            <div className="sa-review">
              <label htmlFor={`sa-reason-${noticeId}`}>
                Review reason
              </label>

              <textarea
                id={`sa-reason-${noticeId}`}
                value={reason}
                onChange={event => setReason(event.target.value)}
                maxLength={5000}
                disabled={busy}
                placeholder="Explain your schedule verification decision"
              />

              <label className="sa-check">
                <input
                  type="checkbox"
                  checked={confirm}
                  disabled={busy}
                  onChange={event => setConfirm(event.target.checked)}
                />
                I have inspected the original notice and reviewed the evidence.
              </label>

              <div className="sa-actions">

                {snapshot.latest_review?.decision === 'VERIFIED' && (
                  <button
                    className="sa-revoke"
                    disabled={busy || !confirm || !reason.trim()}
                    onClick={() => void submit('REVOKED')}
                  >
                    <RotateCcw size={16} /> Revoke verification
                  </button>
                )}

                {editable && (
                  <button
                    className="sa-primary"
                    disabled={
                      busy ||
                      !confirm ||
                      !reason.trim() ||
                      !allAssigned ||
                      !allOwnersChecked
                    }
                    onClick={() => void submit('VERIFIED')}
                  >
                    <CheckCircle2 size={16} /> Verify associations
                  </button>
                )}
              </div>
            </div>
          )}
        </>
      ) : null}
    </div>
  )
}
