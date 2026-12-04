import { apiRequest } from './client'

export type SearchField =
  | 'PROPERTY_NUMBER'
  | 'SURVEY_NUMBER'
  | 'SUBDIVISION_NUMBER'
  | 'TP_NUMBER'
  | 'PLOT_NUMBER'
  | 'LOCATION'

export interface SearchCriterion {
  field_type: SearchField
  search_value: string
  match_type: 'EXACT' | 'CONTAINS' | 'PARTIAL'
}

export interface CustomerNotice {
  id: number
  notice_type: string
  created_at: string
  requires_property_verification: boolean
  property_identity_verified: boolean
  disclaimer: string
}

export interface SearchResponse {
  count: number
  page: number
  page_size: number
  total_pages: number
  has_next: boolean
  has_previous: boolean
  disclaimer: string
  results: CustomerNotice[]
}

export const propertySearchApi = {
  search(criteria: SearchCriterion[], page = 1) {
    return apiRequest<SearchResponse>(
      '/customer/notices/search/',
      {
        method: 'POST',
        body: JSON.stringify({
          match_mode: 'ALL',
          criteria,
          page,
          page_size: 10,
        }),
      },
    )
  },

  detail(id: number) {
    return apiRequest<CustomerNotice>(
      `/customer/notices/${id}/`,
    )
  },
}
