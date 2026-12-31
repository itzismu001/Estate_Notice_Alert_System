import { useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import type { Map, FilterSpecification, StyleSpecification, MapMouseEvent, MapLayerMouseEvent } from 'maplibre-gl'
import { Protocol } from 'pmtiles'
import 'maplibre-gl/dist/maplibre-gl.css'
import {
  SOURCE_LAYER, SOURCE_ID, KARNATAKA_BOUNDS, INSPECT_ZOOM,
  PARCEL_FILL, PARCEL_LINE, PARCEL_LABEL, SELECTED_LINE, readParcel, hasSelectionKey,
} from './cadastralData'
import type { ParcelDetails } from './cadastralData'


// Satellite raster tiles are optional.
// Set VITE_SATELLITE_TILE_URL in .env.local.
const SATELLITE_TILES =
  import.meta.env.VITE_SATELLITE_TILE_URL as string | undefined

const SATELLITE_SOURCE = 'estate-satellite'
const SATELLITE_LAYER = 'estate-satellite-layer'


const GEOGRAPHIC_SOURCE = 'estate-geographic-labels'

function addGeographicLabels(map: Map) {
  if (map.getSource(GEOGRAPHIC_SOURCE)) return

  map.addSource(GEOGRAPHIC_SOURCE, {
    type: 'vector',
    url: 'https://tiles.openfreemap.org/planet/latest',
    attribution:
      'OpenFreeMap © OpenMapTiles · © OpenStreetMap contributors',
  })

  // State, city and town names
  map.addLayer({
    id: 'estate-city-labels',
    type: 'symbol',
    source: GEOGRAPHIC_SOURCE,
    'source-layer': 'place',
    minzoom: 5,
    filter: [
      'in', ['get', 'class'],
      ['literal', ['state', 'province', 'city', 'town']],
    ],
    layout: {
      'text-field': [
        'coalesce',
        ['get', 'name:en'],
        ['get', 'name_en'],
        ['get', 'name'],
      ],
      'text-font': ['Arial', 'sans-serif'],
      'text-size': [
        'interpolate', ['linear'], ['zoom'],
        5, 12, 10, 16, 16, 19,
      ],
      'text-allow-overlap': false,
    },
    paint: {
      'text-color': '#172554',
      'text-halo-color': '#ffffff',
      'text-halo-width': 2,
    },
  }, PARCEL_LABEL)

  // Village and locality names
  map.addLayer({
    id: 'estate-village-labels',
    type: 'symbol',
    source: GEOGRAPHIC_SOURCE,
    'source-layer': 'place',
    minzoom: 11,
    filter: [
      'in', ['get', 'class'],
      ['literal', ['village']],
    ],
    layout: {
      'text-field': [
        'coalesce',
        ['get', 'name:en'],
        ['get', 'name_en'],
        ['get', 'name'],
      ],
      'text-font': ['Arial', 'sans-serif'],
      'text-size': [
        'interpolate', ['linear'], ['zoom'],
        11, 11, 15, 15, 19, 18,
      ],
      'text-allow-overlap': false,
    },
    paint: {
      'text-color': '#064e3b',
      'text-halo-color': '#ffffff',
      'text-halo-width': 2,
    },
  }, PARCEL_LABEL)

}

const emptyFilter: FilterSpecification = ['==', ['get', 'OBJECTID'], -1]

function styleFor(url: string): StyleSpecification {
  return {
    version: 8,
    sources: {
      ...(SATELLITE_TILES ? {
        [SATELLITE_SOURCE]: {
          type: 'raster' as const,
          tiles: [SATELLITE_TILES],
          tileSize: 256,
          attribution: 'Satellite imagery © imagery provider',
        },
      } : {}),
      [SOURCE_ID]: {
        type: 'vector',
        url: `pmtiles://${url}`,
        attribution: 'KGISMAPS · Datameet · indian_cadastrals (reference data)',
      },
    },
    layers: [
      { id: 'background', type: 'background', paint: { 'background-color': '#e8edf0' } },
      ...(SATELLITE_TILES ? [{
        id: SATELLITE_LAYER,
        type: 'raster' as const,
        source: SATELLITE_SOURCE,
        layout: {
          visibility: 'none' as const,
        },
        paint: {
          'raster-opacity': 1,
          'raster-fade-duration': 150,
        },
      }] : []),
      {
        id: PARCEL_FILL, type: 'fill', source: SOURCE_ID, 'source-layer': SOURCE_LAYER,
        paint: {
          'fill-color': ['match', ['get', 'Category'],
            'Parcel', '#82b8ae', 'Forest', '#95a987', 'Settlement', '#cab9a2',
            'River', '#9ebdca', 'Tank', '#9ebdca', 'Reservoir', '#9ebdca',
            'Road', '#c4c5c3', '#c3ced2'],
          'fill-opacity': ['interpolate', ['linear'], ['zoom'], 7, 0.4, 13, 0.52, 16, 0.64],
        },
      },
      {
        id: PARCEL_LINE, type: 'line', source: SOURCE_ID, 'source-layer': SOURCE_LAYER,
        minzoom: 10,
        paint: {
          'line-color': '#456c70',
          'line-opacity': 0.85,
          'line-width': ['interpolate', ['linear'], ['zoom'], 10, 0.35, 13, 0.65, 16, 1.1, 19, 2],
        },
      },
      {
        id: SELECTED_LINE, type: 'line', source: SOURCE_ID, 'source-layer': SOURCE_LAYER,
        minzoom: INSPECT_ZOOM, filter: emptyFilter,
        paint: { 'line-color': '#c85a1a', 'line-width': 3, 'line-opacity': 1 },
      },
      {
        id: PARCEL_LABEL, type: 'symbol', source: SOURCE_ID, 'source-layer': SOURCE_LAYER,
        minzoom: INSPECT_ZOOM,
        filter: ['all', ['==', ['get', 'Category'], 'Parcel'], ['has', 'Label']],
        layout: {
          'text-field': ['to-string', ['get', 'Label']],
          'text-font': ['Arial', 'sans-serif'],
          'text-size': ['interpolate', ['linear'], ['zoom'], 15, 10, 18, 13],
          'text-max-width': 8,
          'text-allow-overlap': false,
        },
        paint: { 'text-color': '#153339', 'text-halo-color': '#f4fbf8', 'text-halo-width': 1.4 },
      },
    ],
  }
}

type Props = {
  url: string
  labels: boolean
  fitRevision: number
  location: { coordinates: [number, number], revision: number } | null
  selection: ParcelDetails | null
  onSelect: (value: ParcelDetails | null) => void
  onStatus: (status: 'loading' | 'ready' | 'error') => void
  onMessage: (message: string) => void
  onZoom: (zoom: number) => void
}

// Exactly one GIS workspace is mounted in the audited StaffHomePage.
// Register once for this module, with cleanup paired to the map instance.
export default function CadastralMap(props: Props) {
  const { url, labels, fitRevision, location, selection, onSelect, onStatus, onMessage, onZoom } = props
  const [satellite, setSatellite] = useState(false)
  const container = useRef<HTMLDivElement>(null)
  const mapRef = useRef<Map | null>(null)
  const actionsRef = useRef({ onSelect, onStatus, onMessage, onZoom })
  useEffect(() => { actionsRef.current = { onSelect, onStatus, onMessage, onZoom } },
    [onSelect, onStatus, onMessage, onZoom])

  useEffect(() => {
    if (!container.current) return
    const protocol = new Protocol()
    let instance: Map | null = null
    let observer: ResizeObserver | null = null
    let registered = false
    let cancelled = false
    let hadError = false

    function selectFeature(event: MapLayerMouseEvent) {
      const map = mapRef.current
      if (hadError) return
      if (!map || map.getZoom() < INSPECT_ZOOM) {
        actionsRef.current.onMessage('Zoom in to level 15 or higher to inspect a source polygon.')
        return
      }
      const features = event.features ?? []
      if (!features.length) return
      // Duplicate tile fragments may be present. Never claim a unique match
      // when multiple distinct source identities overlap at the clicked point.
      const parcels = features.map(feature => readParcel(feature.properties ?? {}))
      const first = parcels[0]
      if (!first) return
      if (parcels.length > 1 && (!hasSelectionKey(first) || parcels.some(parcel =>
        parcel.objectId !== first.objectId ||
        parcel.cadastralId !== first.cadastralId ||
        parcel.villageCode !== first.villageCode ||
        parcel.category !== first.category))) {
        actionsRef.current.onSelect(null)
        actionsRef.current.onMessage('Overlapping or ambiguous source features. No unique selection was made.')
        return
      }
      const nearby: Record<string, string> = {}
      const distances: Record<string, number> = {}
      const click = event.lngLat
      try {
        if (map.getSource(GEOGRAPHIC_SOURCE)) {
          for (const feature of map.querySourceFeatures(GEOGRAPHIC_SOURCE, { sourceLayer: 'place' })) {
            if (feature.geometry.type !== 'Point') continue
            const props = feature.properties
            const kind = props.class === 'village' ? 'Village' :
              ['suburb', 'neighbourhood', 'quarter', 'borough'].includes(props.class) ? 'Locality' : ''
            const name = props['name:en'] || props.name_en || props.name
            if (!kind || typeof name !== 'string' || !name.trim()) continue
            const [x, y] = feature.geometry.coordinates
            if (x === undefined || y === undefined) continue
            const meters = click.distanceTo(new maplibregl.LngLat(x, y))
            if (meters > (kind === 'Village' ? 3000 : 1500) || meters >= (distances[kind] ?? Infinity)) continue
            distances[kind] = meters
            nearby[kind] = name + ' · ' + Math.round(meters) + ' m'
          }
        }
      } catch {
        console.warn('Nearby place labels unavailable')
      }
      actionsRef.current.onSelect({
        ...first, nearby, point: click.lat.toFixed(6) + ', ' + click.lng.toFixed(6),
      })
      actionsRef.current.onMessage(first.category === 'Parcel'
        ? 'Source record selected. This is not a verified property match.'
        : 'Non-parcel source feature selected.')
    }

    try {
      actionsRef.current.onStatus('loading')
      maplibregl.addProtocol('pmtiles', protocol.tile)
      registered = true
      instance = new maplibregl.Map({
        container: container.current,
        style: styleFor(url),
        bounds: KARNATAKA_BOUNDS,
        fitBoundsOptions: { padding: 30, duration: 0 },
        minZoom: 5,
        maxZoom: 19,
        maxBounds: [[73.5, 11], [79.2, 19.1]],
        renderWorldCopies: false,
        attributionControl: { compact: true },
      })
      mapRef.current = instance
      const map = instance
      // Native MapLibre satellite control.
      // React state remains the single source of truth.
      const satelliteControl: maplibregl.IControl = {
        onAdd() {
          const wrapper = document.createElement('div')
          wrapper.className = 'maplibregl-ctrl maplibregl-ctrl-group'

          const button = document.createElement('button')
          button.type = 'button'
          button.title = 'Switch between map and satellite'
          button.setAttribute('aria-label', 'Toggle satellite imagery')
          button.textContent = 'SAT'

          button.style.width = '44px'
          button.style.height = '36px'
          button.style.fontWeight = '700'
          button.style.fontSize = '12px'

          button.onclick = () => {
            if (!SATELLITE_TILES) {
              actionsRef.current.onMessage(
                'Satellite imagery is not configured. Set VITE_SATELLITE_TILE_URL.'
              )
              return
            }

            setSatellite(current => {
              const next = !current
              button.textContent = next ? 'MAP' : 'SAT'
              button.title = next
                ? 'Switch to normal map'
                : 'Switch to satellite'
              return next
            })
          }

          wrapper.appendChild(button)
          return wrapper
        },
        onRemove() {},
      }

      map.addControl(satelliteControl, 'top-left')
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
      map.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-left')
      map.on('error', (event) => {
        // Satellite imagery is optional. Do not invalidate cadastral
        // availability when the satellite provider fails.
        const sourceId = (
          event as typeof event & { sourceId?: string }
        ).sourceId

        if (sourceId === GEOGRAPHIC_SOURCE) {
          if (!cancelled) {
            console.warn('Geographic label source unavailable.')
          }
          return
        }

        if (sourceId === SATELLITE_SOURCE) {
          if (!cancelled) {
            actionsRef.current.onMessage(
              'Satellite imagery failed to load. Cadastral data remains available.'
            )
          }
          return
        }

        // Do not convert a missing/failed tile into a "no property found" result.
        if (!cancelled) {
          hadError = true
          actionsRef.current.onStatus('error')
          actionsRef.current.onSelect(null)
          actionsRef.current.onMessage('The local cadastral tile service could not load map data. Check the service and retry.')
        }
      })
      map.on('load', () => {
        if (cancelled) return
        if (!hadError) {
          actionsRef.current.onStatus('ready')

          try {
            addGeographicLabels(map)
          } catch {
            console.warn('Geographic labels could not be loaded.')
          }
        }

        actionsRef.current.onZoom(map.getZoom())
      })
      map.on('zoomend', () => {
        actionsRef.current.onZoom(map.getZoom())
        if (map.getZoom() < INSPECT_ZOOM) actionsRef.current.onSelect(null)
      })
      map.on('click', PARCEL_FILL, selectFeature)
      map.on('mousemove', PARCEL_FILL, () => {
        map.getCanvas().style.cursor = map.getZoom() >= INSPECT_ZOOM ? 'pointer' : ''
      })
      map.on('mouseleave', PARCEL_FILL, () => { map.getCanvas().style.cursor = '' })
      map.on('click', (event: MapMouseEvent) => {
        if (map.isStyleLoaded() && !map.queryRenderedFeatures(event.point, { layers: [PARCEL_FILL] }).length) {
          actionsRef.current.onSelect(null)
          actionsRef.current.onMessage('No visible source feature at this point. Coverage may be incomplete.')
        }
      })
      observer = new ResizeObserver(() => map.resize())
      observer.observe(container.current)
    } catch {
      actionsRef.current.onStatus('error')
      actionsRef.current.onMessage('Map initialization failed. Check browser WebGL support and retry.')
    }
    return () => {
      cancelled = true
      observer?.disconnect()
      instance?.remove()
      mapRef.current = null
      if (registered) maplibregl.removeProtocol('pmtiles')
    }
  }, [url])

  // Toggle satellite without replacing the map style.
  // This preserves PMTiles, parcel selection and map position.
  useEffect(() => {
    const map = mapRef.current
    if (!map) return

    const apply = () => {
      if (map.getLayer(SATELLITE_LAYER)) {
        map.setLayoutProperty(
          SATELLITE_LAYER,
          'visibility',
          satellite ? 'visible' : 'none'
        )
      }

      if (map.getLayer(PARCEL_FILL)) {
        map.setPaintProperty(
          PARCEL_FILL,
          'fill-opacity',
          satellite
            ? 0.08
            : [
                'interpolate', ['linear'], ['zoom'],
                7, 0.4, 13, 0.52, 16, 0.64,
              ]
        )
      }

      if (map.getLayer(PARCEL_LINE)) {
        map.setPaintProperty(
          PARCEL_LINE,
          'line-color',
          satellite ? '#fff3a3' : '#456c70'
        )
        map.setPaintProperty(
          PARCEL_LINE,
          'line-width',
          satellite
            ? [
                'interpolate', ['linear'], ['zoom'],
                10, 0.8, 13, 1.2, 16, 2, 19, 2.8,
              ]
            : [
                'interpolate', ['linear'], ['zoom'],
                10, 0.35, 13, 0.65, 16, 1.1, 19, 2,
              ]
        )
      }

      if (map.getLayer(PARCEL_LABEL)) {
        map.setPaintProperty(
          PARCEL_LABEL,
          'text-color',
          satellite ? '#ffffff' : '#153339'
        )
        map.setPaintProperty(
          PARCEL_LABEL,
          'text-halo-color',
          satellite ? '#111827' : '#f4fbf8'
        )
        map.setPaintProperty(
          PARCEL_LABEL,
          'text-halo-width',
          satellite ? 2 : 1.4
        )
      }
    }

    if (map.isStyleLoaded()) apply()
    else map.once('load', apply)

    return () => { map.off('load', apply) }
  }, [satellite, url])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    const apply = () => {
      if (map.getLayer(PARCEL_LABEL)) map.setLayoutProperty(PARCEL_LABEL, 'visibility', labels ? 'visible' : 'none')
    }
    if (map.isStyleLoaded()) apply()
    else map.once('load', apply)
    return () => { map.off('load', apply) }
  }, [labels, url])

  useEffect(() => {
    const map = mapRef.current
    if (!map) return
    const apply = () => {
      if (!map.getLayer(SELECTED_LINE)) return
      const filter: FilterSpecification = selection && hasSelectionKey(selection)
        ? ['all', ['==', ['get', 'OBJECTID'], selection.objectId],
          ['==', ['get', 'KGISCadastralID'], selection.cadastralId],
          ['==', ['get', 'KGISVillageCode'], selection.villageCode],
          ['==', ['get', 'Category'], 'Parcel']]
        : emptyFilter
      map.setFilter(SELECTED_LINE, filter)
    }
    if (map.isStyleLoaded()) apply()
    else map.once('load', apply)
    return () => { map.off('load', apply) }
  }, [selection, url])

  useEffect(() => {
    if (fitRevision > 0) {
      mapRef.current?.fitBounds(KARNATAKA_BOUNDS, { padding: 30, duration: 0 })
    }
  }, [fitRevision])

  useEffect(() => {
    if (location) mapRef.current?.jumpTo({ center: location.coordinates, zoom: 17 })
  }, [location])

  return <div className="gis-map-canvas" ref={container} role="region" aria-label="Karnataka source cadastral map" />
}
