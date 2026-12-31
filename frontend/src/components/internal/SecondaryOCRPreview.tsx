import { useEffect, useRef, useState } from 'react'
import { ScanText } from 'lucide-react'
import { apiRequest, ApiError } from '../../api/client'
import OCRRecommendation from './OCRRecommendation'
import './SecondaryOCRPreview.css'

type Page = {
  id: number
  document_page__page_number: number
  page_sequence: number
}

type Preview = {
  read_only: boolean
  verified: boolean
  human_review_required: boolean
  automatic_alert_allowed: boolean
  notice_id: number
  notice_page_id: number
  engine: string
  recognition_seconds: number
  total_regions: number
  regions: { index: number; text: string; confidence: number }[]
  existing_property_entities: {
    id: number
    entity_type: string
    value: string
    confidence: string
  }[]
}

function previewError(err: unknown) {
  if (err instanceof ApiError) {
    if (err.status === 409) return 'The notice changed. Reload it before running OCR again.'
    if (err.status === 429) return 'Another OCR preview is running or cooling down. Wait briefly and retry.'
    if (err.status === 403) return 'Manager authorization is required.'
    if (typeof err.data === 'object' && err.data !== null && 'detail' in err.data &&
      typeof err.data.detail === 'string') return err.data.detail
  }
  return 'Unable to run secondary OCR. Try again or contact the system owner.'
}

export default function SecondaryOCRPreview({
  noticeId, updatedAt, pages, loadedCrops, disabled, onBusyChange, onPreviewStarted,
  canCorrect, onCorrected,
}: {
  noticeId: number
  updatedAt: string
  pages: Page[]
  loadedCrops: number[]
  disabled: boolean
  onBusyChange: (busy: boolean) => void
  onPreviewStarted: () => void
  canCorrect: boolean
  onCorrected: () => Promise<void>
}) {
  const [pageId, setPageId] = useState(pages[0]?.id ?? 0)
  const [running, setRunning] = useState(false)
  const [result, setResult] = useState<Preview | null>(null)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [target, setTarget] = useState<Preview['existing_property_entities'][number] | null>(null)
  const [correctedValue, setCorrectedValue] = useState('')
  const [reason, setReason] = useState('')
  const [confirmed, setConfirmed] = useState(false)
  const [saving, setSaving] = useState(false)
  const [correctionError, setCorrectionError] = useState('')
  const mutationRef = useRef(false)
  const requestRef = useRef<AbortController | null>(null)
  const ready = pages.some(page => page.id === pageId) && loadedCrops.includes(pageId)

  useEffect(() => () => {
    requestRef.current?.abort()
  }, [])

  function clearCorrection() {
    setTarget(null)
    setCorrectedValue('')
    setReason('')
    setConfirmed(false)
    setCorrectionError('')
  }

  function beginCorrection(entity: Preview['existing_property_entities'][number]) {
    clearCorrection()
    setTarget(entity)
    setCorrectedValue(entity.value)
    onPreviewStarted()
  }

  const visibleRegions = result?.regions.filter(region =>
    region.text.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase())) ?? []
  const sourceReady = pages.length > 0 && pages.every(page => loadedCrops.includes(page.id))
  const canSave = canCorrect && ready && sourceReady && !disabled && !running &&
    !saving && !!target && !!result && !!correctedValue.trim() &&
    correctedValue.trim() !== target.value && !!reason.trim() && confirmed

  async function saveCorrection() {
    if (!canSave || !target || !result || mutationRef.current) return
    mutationRef.current = true
    setSaving(true)
    onBusyChange(true)
    onPreviewStarted()
    setCorrectionError('')
    let submitted = false
    try {
      const response = await apiRequest<{
        notice_id: number
        notice_status: string
        requires_property_verification: boolean
        automatic_alert_allowed: boolean
      }>(`/internal/notices/${noticeId}/correct-identifier/`, {
        method: 'POST',
        body: JSON.stringify({
          entity_id: target.id,
          page_id: result.notice_page_id,
          expected_updated_at: updatedAt,
          expected_value: target.value,
          new_value: correctedValue.trim(),
          reason: reason.trim(),
          confirmed_original: confirmed,
        }),
      })
      submitted = true
      if (response.notice_id !== noticeId || response.notice_status !== 'NEEDS_REVIEW' ||
        response.requires_property_verification !== true || response.automatic_alert_allowed !== false) {
        throw new Error('Unexpected correction response')
      }
      clearCorrection()
      setResult(null)
      await onCorrected()
    } catch (err) {
      if (submitted || !(err instanceof ApiError)) {
        clearCorrection()
        setResult(null)
        setError('The correction may have been saved. Reload the notice before continuing.')
      } else if (err.status === 409) {
        clearCorrection()
        setResult(null)
        setError('The notice or identifier changed. Reload the notice before correcting.')
      } else {
        const detail = typeof err.data === 'object' && err.data !== null && 'detail' in err.data &&
          typeof err.data.detail === 'string' ? err.data.detail : ''
        setCorrectionError(detail || (err.status === 403
          ? 'You are not authorized to correct this identifier.'
          : 'Correction was not accepted. Check the value and reason, then try again.'))
      }
    } finally {
      mutationRef.current = false
      setSaving(false)
      onBusyChange(false)
    }
  }

  async function run() {
    if (running || saving || disabled || !ready || requestRef.current || mutationRef.current) return
    const controller = new AbortController()
    requestRef.current = controller
    setRunning(true)
    onBusyChange(true)
    onPreviewStarted()
    setError('')
    setSearch('')
    clearCorrection()
    setResult(null)

    try {
      const data = await apiRequest<Preview>(
        `/internal/notices/${noticeId}/pages/${pageId}/secondary-ocr/`,
        {
          method: 'POST',
          body: JSON.stringify({ expected_updated_at: updatedAt }),
          signal: controller.signal,
        },
      )
      if (controller.signal.aborted) return
      if (data.notice_id !== noticeId || data.notice_page_id !== pageId ||
        data.read_only !== true || data.verified !== false ||
        data.human_review_required !== true || data.automatic_alert_allowed !== false) {
        setError('Unexpected OCR response. No evidence was accepted.')
        return
      }
      setResult(data)
    } catch (err) {
      if (!controller.signal.aborted) setError(previewError(err))
    } finally {
      requestRef.current = null
      if (!controller.signal.aborted) setRunning(false)
      onBusyChange(false)
    }
  }

  return (
    <section className="nw-section secondary-ocr">
      <div className="secondary-ocr-heading">
        <div>
          <h3>Secondary OCR review</h3>
          <p className="nw-help">Run EasyOCR on the original PDF to inspect uncertain readings.
            Running OCR is read-only. Any correction requires a separate manual confirmation.</p>
        </div>
        <button className="eg-primary-action" disabled={disabled || running || !ready}
          onClick={() => void run()}>
          <ScanText size={17} aria-hidden="true" /> {running ? 'Running OCR…' : 'Re-run OCR'}
        </button>
      </div>
      <label className="secondary-ocr-page">
        Notice page
        <select value={pageId} disabled={disabled || running || !pages.length}
          onChange={event => {
            setPageId(Number(event.target.value))
            setResult(null)
            setSearch('')
            clearCorrection()
            setError('')
          }}>
          {!pages.length && <option value={0}>No linked pages</option>}
          {pages.map(page => <option key={page.id} value={page.id}>
            Page {page.document_page__page_number} · Notice part {page.page_sequence}
          </option>)}
        </select>
      </label>
      {canCorrect && pages.some(page => page.id === pageId) && (
        <OCRRecommendation noticeId={noticeId} pageId={pageId} updatedAt={updatedAt} />
      )}
      {!ready && <p className="nw-help">Load the original image for the selected page first.</p>}
      {running && <p role="status" className="secondary-ocr-status">Processing the selected page locally. Please wait.</p>}
      {error && <p role="alert" className="cw-returned">{error}</p>}
      {result && (
        <>
          <div className="secondary-ocr-summary" role="status">
            <strong>Preview complete</strong>
            <span>{result.engine} · {result.recognition_seconds.toFixed(2)} s · {result.total_regions} detected regions</span>
            <span className="nw-badge" data-state="needs review">Unverified evidence</span>
          </div>
          <div className="secondary-ocr-grid">
            <div className="secondary-ocr-panel">
              <h4>Existing property identifiers</h4>
              {result.existing_property_entities.length ? (
                <div className="secondary-ocr-scroll">
                  <table className="eg-table">
                    <thead><tr><th>Identifier</th><th>Confidence</th>{canCorrect && <th>Action</th>}</tr></thead>
                    <tbody>{result.existing_property_entities.map(entity => (
                      <tr key={entity.id}><td>{entity.value}<small>{entity.entity_type.replaceAll('_', ' ')}</small></td>
                        <td>{entity.confidence}</td>{canCorrect && <td>
                          <button type="button" className="cw-link"
                            disabled={disabled || running || saving || !sourceReady}
                            onClick={() => beginCorrection(entity)}>Correct</button>
                        </td>}</tr>
                    ))}</tbody>
                  </table>
                </div>
              ) : <p className="nw-help">No stored property identifiers.</p>}
            </div>
            <div className="secondary-ocr-panel">
              <h4>EasyOCR evidence</h4>
              <label className="secondary-ocr-search">
                Search recognised text
                <input value={search} onChange={event => setSearch(event.target.value)}
                  placeholder="Search a reading" disabled={saving} />
              </label>
              {visibleRegions.length ? (
                <div className="secondary-ocr-scroll">
                  <table className="eg-table">
                    <thead><tr><th>Recognised text</th><th>Score</th></tr></thead>
                    <tbody>{visibleRegions.map(region => (
                      <tr key={region.index}>
                        <td className="secondary-ocr-text">{region.text}</td>
                        <td>{region.confidence.toFixed(3)}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
              ) : <p className="nw-help">{search.trim() ? 'No readings match your search.' : 'No identifier-related text regions were detected.'}</p>}
            </div>
          </div>
          {canCorrect && !sourceReady && <p className="nw-help">Load all original notice images before correcting.</p>}
          {target && canCorrect && (
            <div className="secondary-ocr-panel identifier-correction">
              <h4>Correct property identifier</h4>
              <p>Current value: <strong>{target.value}</strong></p>
              <p className="nw-help">Compare the selected original notice page with the OCR readings. Enter the exact identifier, including its prefix if present. The OCR score does not verify the correction.</p>
              <label>
                Corrected value
                <input value={correctedValue} maxLength={2000}
                  disabled={disabled || saving} onChange={event => {
                    setCorrectedValue(event.target.value)
                    setConfirmed(false)
                  }} />
              </label>
              <label>
                Correction reason
                <textarea value={reason} maxLength={4500} rows={3}
                  disabled={disabled || saving} onChange={event => setReason(event.target.value)}
                  placeholder="Explain what you checked in the original newspaper." />
              </label>
              <label className="nw-confirm">
                <input type="checkbox" checked={confirmed} disabled={disabled || saving || !sourceReady}
                  onChange={event => setConfirmed(event.target.checked)} />
                I inspected the original notice and confirmed this corrected value.
              </label>
              {correctionError && <p role="alert" className="cw-returned">{correctionError}</p>}
              <div className="cw-actions">
                <button type="button" className="cw-link" disabled={saving || disabled}
                  onClick={clearCorrection}>Cancel</button>
                <button type="button" className="eg-primary-action" disabled={!canSave}
                  onClick={() => void saveCorrection()}>{saving ? 'Saving…' : 'Save correction'}</button>
              </div>
              <p className="nw-help">The original OCR evidence and audit history are retained. The notice stays awaiting review, and the corrected identifier remains low confidence.</p>
            </div>
          )}
          <p className="cw-returned">Compare these readings with the original newspaper. An OCR score is not proof of accuracy.
            The preview does not add candidates to the existing candidate-review workflow or authorize alerts.</p>
        </>
      )}
    </section>
  )
}
