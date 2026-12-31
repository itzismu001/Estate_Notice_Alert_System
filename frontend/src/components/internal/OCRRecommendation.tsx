import { useEffect, useState } from 'react'
import { apiRequest } from '../../api/client'

type Recommendation = {
  notice_id: number
  notice_page_id: number
  notice_updated_at: string
  recommended: boolean
  reason_codes: string[]
  read_only: boolean
  verified: boolean
  human_review_required: boolean
  automatic_alert_allowed: boolean
}

const REASONS: Record<string, string> = {
  NO_STORED_IDENTIFIERS: 'No property identifiers are stored for this notice.',
  UNCERTAIN_IDENTIFIER_CONFIDENCE: 'One or more stored identifiers have less than high confidence.',
  EMPTY_STORED_IDENTIFIER: 'An existing identifier has no recorded value.',
  PAGE_TEXT_UNAVAILABLE: 'Primary OCR text is unavailable for the selected page.',
  PAGE_TEXT_LIMIT: 'The selected page exceeds the advisory text inspection limit.',
  INVALID_SUBJECT_IDENTIFIER: 'The original Kannada OCR text contains an incomplete or malformed subject identifier.',
  INVALID_BOUNDARY_IDENTIFIER: 'The original Kannada OCR text contains an incomplete or malformed boundary identifier.',
}

export default function OCRRecommendation({ noticeId, pageId, updatedAt }: {
  noticeId: number
  pageId: number
  updatedAt: string
}) {
  const key = JSON.stringify([noticeId, pageId, updatedAt])
  const [state, setState] = useState<{ key: string; recommendation?: Recommendation; unavailable?: boolean } | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const result = await apiRequest<Recommendation>(
          `/internal/notices/${noticeId}/pages/${pageId}/secondary-ocr/`,
          { signal: controller.signal },
        )
        if (controller.signal.aborted) return
        if (result.notice_id !== noticeId || result.notice_page_id !== pageId ||
          Date.parse(result.notice_updated_at) !== Date.parse(updatedAt) ||
          typeof result.recommended !== 'boolean' ||
          !Array.isArray(result.reason_codes) ||
          result.read_only !== true || result.verified !== false ||
          result.human_review_required !== true || result.automatic_alert_allowed !== false) {
          setState({ key, unavailable: true })
          return
        }
        setState({ key, recommendation: result })
      } catch {
        if (!controller.signal.aborted) setState({ key, unavailable: true })
      }
    }
    void load()
    return () => controller.abort()
  }, [key, noticeId, pageId, updatedAt])

  const current = state?.key === key ? state : null
  if (!current) return <p className="nw-help" role="status">Checking OCR review indicators…</p>
  if (current.unavailable || !current.recommendation) {
    return <p className="nw-help">OCR recommendation unavailable. Reload the notice if necessary; manual OCR and normal review remain separate actions.</p>
  }

  const result = current.recommendation
  return (
    <div className={result.recommended ? 'ocr-recommendation cw-returned' : 'ocr-recommendation ocr-recommendation-neutral'} role="status">
      <strong>{result.recommended ? 'Secondary OCR recommended' : 'No secondary OCR trigger detected'}</strong>
      {result.recommended && (
        <ul>{result.reason_codes.map(code => (
          <li key={code}>{REASONS[code] || 'Additional original evidence inspection is recommended.'}</li>
        ))}</ul>
      )}
      <p>{result.recommended
        ? 'Inspect the original notice and optionally run EasyOCR. Existing values and review status are unchanged.'
        : 'These limited checks do not establish accuracy. Inspect the original notice before approval.'}</p>
    </div>
  )
}
