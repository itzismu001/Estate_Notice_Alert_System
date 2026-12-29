import { useEffect, useState } from 'react'
import { apiRequest, ApiError } from '../../api/client'

type Candidate = {
  key: string
  entity_type: string
  value: string
  context: string
  source_text: string
  replacement_ids: number[]
  allow_add: boolean
}

type ReviewData = {
  candidate_review: {
    digest: string | null
    evidence_id: number | null
    candidates: Candidate[]
    can_edit: boolean
    message: string
  } | null
  entities: { id: number; value: string }[]
}

function errorText(error: unknown) {
  if (error instanceof ApiError && error.status === 409) {
    return 'The notice or evidence changed. Reload candidates and inspect again.'
  }
  return error instanceof ApiError
    ? JSON.stringify(error.data)
    : error instanceof Error ? error.message : 'Unable to review candidates.'
}

export default function CandidateReview({
  noticeId, sourceReady, disabled, onBusyChange, onSaved,
}: {
  noticeId: number
  sourceReady: boolean
  disabled: boolean
  onBusyChange: (busy: boolean) => void
  onSaved: () => Promise<void>
}) {
  const endpoint = `/internal/notices/${noticeId}/schedule-associations/`
  const [data, setData] = useState<ReviewData | null>(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [selected, setSelected] = useState<string[]>([])
  const [replacements, setReplacements] = useState<Record<string, number>>({})
  const [reason, setReason] = useState('')
  const [confirm, setConfirm] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    let active = true
    apiRequest<ReviewData>(endpoint, { signal: controller.signal })
      .then(result => { if (active) setData(result) })
      .catch(err => { if (active) setError(errorText(err)) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false; controller.abort() }
  }, [endpoint, refresh])

  const snapshot = data?.candidate_review
  const locked = disabled || saving || loading
  const choices = snapshot?.candidates.filter(item => selected.includes(item.key)) ?? []
  const ready = !locked && sourceReady && !!snapshot?.can_edit && !!snapshot.digest &&
    choices.length > 0 && choices.every(item =>
      item.allow_add || item.replacement_ids.includes(replacements[item.key])
    ) && confirm && !!reason.trim()

  function reload() {
    setData(null)
    setLoading(true)
    setError('')
    setReason('')
    setConfirm(false)
    setSelected([])
    setReplacements({})
    setRefresh(value => value + 1)
  }

  async function save() {
    if (!ready || !snapshot?.digest) return
    setSaving(true)
    onBusyChange(true)
    setError('')
    try {
      await apiRequest<{ saved: number }>(endpoint, {
        method: 'PATCH',
        body: JSON.stringify({
          expected_digest: snapshot.digest,
          selections: choices.map(item => ({
            candidate_key: item.key,
            replace_entity_id: replacements[item.key] || null,
          })),
          reason: reason.trim(),
          confirm,
        }),
      })
      reload()
      try {
        await onSaved()
      } catch {
        setError('Candidates were saved, but the notice could not be refreshed. Reload the notice before continuing.')
      }
    } catch (err) {
      setError(errorText(err))
    } finally {
      setSaving(false)
      onBusyChange(false)
    }
  }

  return (
    <section className="nw-section">
      <h3>Review property candidates</h3>
      <p className="nw-help">
        Compare candidates with the original image. Save only the identifiers
        that belong to the subject property; notice approval and property
        association verification are separate.
      </p>
      {error && <p role="alert" className="cw-returned">{error}</p>}
      {loading ? <p role="status">Loading candidates…</p> :
        !snapshot ? <p>{error ? 'Candidate review unavailable.' : 'Manager permissions required.'}</p> :
        !snapshot.can_edit ? <p>{snapshot.message}</p> : (
          <>
            <p className="nw-help">Extraction evidence #{snapshot.evidence_id}</p>
            <table className="eg-table" aria-label="Unverified property candidates">
              <thead><tr>
                <th>Include</th><th>Identifier</th><th>Source context</th><th>Action</th>
              </tr></thead>
              <tbody>
                {snapshot.candidates.map(item => (
                  <tr key={item.key}>
                    <td>
                      <input type="checkbox" aria-label={`Select ${item.value}`}
                        checked={selected.includes(item.key)}
                        disabled={locked || !sourceReady}
                        onChange={event => {
                          const checked = event.target.checked
                          setSelected(previous => checked
                            ? [...previous, item.key]
                            : previous.filter(key => key !== item.key))
                          setConfirm(false)
                        }} />
                    </td>
                    <td>{item.value}</td>
                    <td>
                      {item.context}
                      <details>
                        <summary>Source evidence</summary>
                        <p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{item.source_text}</p>
                      </details>
                    </td>
                    <td>
                      {item.allow_add ? 'Add unverified entity' : (
                        <select aria-label={`Entity to correct for ${item.value}`}
                          value={replacements[item.key] || ''}
                          disabled={locked || !sourceReady || !selected.includes(item.key)}
                          onChange={event => {
                            setReplacements(previous => ({ ...previous, [item.key]: Number(event.target.value) }))
                            setConfirm(false)
                          }}>
                          <option value="">Choose entity to correct</option>
                          {item.replacement_ids.map(id => (
                            <option key={id} value={id}>{data?.entities.find(row => row.id === id)?.value ?? `Entity #${id}`}</option>
                          ))}
                        </select>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!sourceReady && <p className="cw-returned">Wait for the original notice image to load before reviewing.</p>}
            <label className="cw-reason">
              Review reason
              <textarea maxLength={5000} value={reason} disabled={locked}
                placeholder="Explain what you confirmed in the original notice"
                onChange={event => setReason(event.target.value)} />
            </label>
            <label className="nw-confirm">
              <input type="checkbox" checked={confirm} disabled={locked || !sourceReady || !choices.length}
                onChange={event => setConfirm(event.target.checked)} />
              I checked the selected identifiers against the original evidence.
            </label>
          </>
        )}
      <div className="cw-actions">
        <button className="cw-link" disabled={locked} onClick={reload}>Reload candidates</button>
        {snapshot?.can_edit && <button className="eg-primary-action" disabled={!ready}
          onClick={() => void save()}>{saving ? 'Saving…' : 'Save selected candidates'}</button>}
      </div>
    </section>
  )
}
