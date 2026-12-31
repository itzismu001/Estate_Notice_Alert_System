import { useEffect, useRef } from 'react'
import maplibregl from 'maplibre-gl'
import type { Map, FilterSpecification, StyleSpecification, MapMouseEvent, MapLayerMouseEvent } from 'maplibre-gl'
import { Protocol } from 'pmtiles'
import 'maplibre-gl/dist/maplibre-gl.css'
import {
  SOURCE_LAYER, SOURCE_ID, KARNATAKA_BOUNDS, INSPECT_ZOOM,
  PARCEL_FILL, PARCEL_LINE, PARCEL_LABEL, SELECTED_LINE, readParcel, hasSelectionKey,
} from './cadastralData'
import type { ParcelDetails } from './cadastralData'

const emptyFilter: FilterSpecification = ['==', ['get', 'OBJECTID'], -1]

function styleFor(url: string): StyleSpecification {
  return {
    version: 8,
    sources: {
      [SOURCE_ID]: {
        type: 'vector',
        url: `pmtiles://${url}`,
        attribution: 'KGISMAPS · Datameet · indian_cadastrals (reference data)',
      },
    },
    layers: [
      { id: 'background', type: 'background', paint: { 'background-color': '#e8edf0' } },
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
      actionsRef.current.onSelect(first)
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
      map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right')
      map.addControl(new maplibregl.ScaleControl({ unit: 'metric' }), 'bottom-left')
      map.on('error', () => {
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
        if (!hadError) actionsRef.current.onStatus('ready')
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
