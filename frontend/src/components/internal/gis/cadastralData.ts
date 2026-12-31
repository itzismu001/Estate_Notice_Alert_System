export const SOURCE_LAYER = 'KGISMAPS_KN_Cadastrals'
export const KARNATAKA_BOUNDS: [[number, number], [number, number]] = [
  [74.085509, 11.607915], [78.587788, 18.477605],
]
export const INSPECT_ZOOM = 15
export const PARCEL_FILL = 'kgis-parcel-fill'
export const PARCEL_LINE = 'kgis-parcel-line'
export const PARCEL_LABEL = 'kgis-parcel-label'
export const SELECTED_LINE = 'kgis-selected-line'
export const SOURCE_ID = 'kgis-cadastrals'

export type ParcelProperties = Record<string, unknown>
export type ParcelDetails = {
  label: string
  survey: string
  hissa: string
  category: string
  hissaCategory: string
  villageCode: string
  lgdCode: string
  objectId: number | null
  cadastralId: number | null
}

function rawText(value: unknown): string {
  if (typeof value === 'string') return value.trim().slice(0, 250)
  if (typeof value === 'number' && Number.isFinite(value)) return String(value)
  return ''
}
function positiveId(value: unknown): number | null {
  return typeof value === 'number' && Number.isSafeInteger(value) && value > 0 ? value : null
}

// Preserve source fields separately. A label, number, or Hissa status does not
// establish a legal parcel identity, ownership, or a verified property match.
export function readParcel(properties: ParcelProperties): ParcelDetails {
  return {
    label: rawText(properties.Label),
    survey: rawText(properties.Surveynumber_Old),
    hissa: rawText(properties.HissaNo),
    category: rawText(properties.Category),
    hissaCategory: rawText(properties.HissaCategory),
    villageCode: rawText(properties.KGISVillageCode),
    lgdCode: positiveId(properties.LGD_VillageCode) === null ? '' : rawText(properties.LGD_VillageCode),
    objectId: positiveId(properties.OBJECTID),
    cadastralId: positiveId(properties.KGISCadastralID),
  }
}

export function hasSelectionKey(details: ParcelDetails): boolean {
  return details.objectId !== null && details.cadastralId !== null &&
    !!details.villageCode && details.category === 'Parcel'
}

export function coordinateInKarnataka(latitude: string, longitude: string): [number, number] | null {
  if (!latitude.trim() || !longitude.trim()) return null
  const lat = Number(latitude), lon = Number(longitude)
  const [[west, south], [east, north]] = KARNATAKA_BOUNDS
  if (!Number.isFinite(lat) || !Number.isFinite(lon) ||
      lat < south || lat > north || lon < west || lon > east) return null
  return [lon, lat]
}

// Deliberately local-development only. Production requires an approved,
// authenticated tile service, not a public or arbitrary remote URL.
export function localTileUrl(dev: boolean, hostname: string): string | null {
  return dev && (hostname === 'localhost' || hostname === '127.0.0.1')
    ? 'http://127.0.0.1:8787/karnataka.pmtiles'
    : null
}
