import { useState } from 'react'
import type { FormEvent } from 'react'
import { LocateFixed, MapPinned, RefreshCw, Search, Layers } from 'lucide-react'
import CadastralMap from './CadastralMap'
import { coordinateInKarnataka, INSPECT_ZOOM, localTileUrl } from './cadastralData'
import type { ParcelDetails } from './cadastralData'
import './GISWorkspace.css'

const sourceUrl = localTileUrl(import.meta.env.DEV, window.location.hostname)

export default function GISWorkspace() {
  const [status, setStatus] = useState<'loading' | 'ready' | 'error'>('loading')
  const [revision, setRevision] = useState(0)
  const [fitRevision, setFitRevision] = useState(0)
  const [labels, setLabels] = useState(true)
  const [selection, setSelection] = useState<ParcelDetails | null>(null)
  const [message, setMessage] = useState('')
  const [zoom, setZoom] = useState(0)
  const [latitude, setLatitude] = useState('')
  const [longitude, setLongitude] = useState('')
  const [locationError, setLocationError] = useState('')
  const [location, setLocation] = useState<{ coordinates: [number, number], revision: number } | null>(null)

  function retry() {
    setStatus('loading')
    setMessage('')
    setSelection(null)
    setRevision(value => value + 1)
  }

  function goToCoordinates(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const coordinates = coordinateInKarnataka(latitude, longitude)
    if (!coordinates) {
      setLocationError('Enter latitude and longitude within the source dataset extent.')
      return
    }
    setLocationError('')
    setSelection(null)
    setMessage('')
    setLocation(previous => ({ coordinates, revision: (previous?.revision ?? 0) + 1 }))
  }

  return (
    <section className="gis-workspace" aria-label="GIS property mapping">
      <header className="gis-toolbar">
        <div>
          <h2><MapPinned size={22} aria-hidden="true" /> Karnataka survey map</h2>
          <p>KGIS cadastral reference · Survey and Hissa source records</p>
        </div>
        <div className="gis-actions">
          <button type="button" className="gis-button" disabled={!sourceUrl || status !== 'ready'}
            onClick={() => { setSelection(null); setMessage(''); setFitRevision(value => value + 1) }}>
            <LocateFixed size={17} aria-hidden="true" /> Karnataka extent
          </button>
          <button type="button" className="gis-button" disabled={!sourceUrl}
            onClick={retry}><RefreshCw size={16} aria-hidden="true" /> Reload map</button>
        </div>
      </header>

      <div className="gis-layout">
        <aside className="gis-sidebar-panel" aria-label="Map controls and selected record">
          <section className="gis-sidebar-section">
            <h3><Layers size={17} aria-hidden="true" /> Survey boundaries</h3>
            <label className="gis-label-toggle">
              <input type="checkbox" checked={labels}
                onChange={event => setLabels(event.target.checked)} />
              Show survey / Hissa source labels
            </label>
            <div className="gis-source-status" role="status">
              {!sourceUrl ? 'Production GIS service not connected' :
                status === 'ready' ? `Map connected · Zoom ${zoom.toFixed(1)}` :
                status === 'loading' ? 'Connecting to local tile service…' : 'Tile service unavailable'}
            </div>
            <p className="gis-help">Zoom to level {INSPECT_ZOOM} or closer and select a polygon. Source tiles stop at zoom 13; deeper zooms magnify the same generalized geometry.</p>
          </section>

          <form className="gis-sidebar-section" onSubmit={goToCoordinates}>
            <h3><LocateFixed size={17} aria-hidden="true" /> Go to coordinates</h3>
            <label className="gis-field">Latitude
              <input type="number" step="any" value={latitude}
                onChange={event => setLatitude(event.target.value)}
                placeholder="11.607915 to 18.477605" required />
            </label>
            <label className="gis-field">Longitude
              <input type="number" step="any" value={longitude}
                onChange={event => setLongitude(event.target.value)}
                placeholder="74.085509 to 78.587788" required />
            </label>
            {locationError && <p className="gis-error" role="alert">{locationError}</p>}
            <button type="submit" className="gis-button gis-primary"
              disabled={!sourceUrl || status !== 'ready'}>Locate on map</button>
          </form>

          <section className="gis-sidebar-section">
            <h3><Search size={17} aria-hidden="true" /> Survey search</h3>
            <label className="gis-field">District / Taluk / Hobli / Revenue village
              <input disabled placeholder="Location directory not connected" />
            </label>
            <label className="gis-field">Survey / subdivision
              <input disabled placeholder="e.g. 42/1" />
            </label>
            <button type="button" className="gis-button gis-primary" disabled>Find survey parcel</button>
            <p className="gis-help">Exact statewide search requires the GIS backend. A survey number alone is not unique.</p>
          </section>
        </aside>

        <div className="gis-map-panel">
          <div className="gis-map-header">
            <div><strong>Cadastral reference layer</strong><small>KGISMAPS_KN_Cadastrals</small></div>
            <span className="gis-reference-label">Reference only</span>
          </div>
          <div className="gis-map-frame">
            {sourceUrl ? (
              <CadastralMap key={revision} url={sourceUrl} labels={labels} fitRevision={fitRevision}
                location={location} selection={selection} onSelect={setSelection} onStatus={setStatus}
                onMessage={setMessage} onZoom={setZoom} />
            ) : (
              <div className="gis-map-canvas gis-unavailable">
                <MapPinned size={32} aria-hidden="true" />
                <strong>GIS tile service not connected</strong>
                <p>The development map requires a local server. Production access remains disabled until the authenticated GIS service is ready.</p>
              </div>
            )}
            {sourceUrl && status === 'error' && <div className="gis-map-notice" role="alert">
              <strong>Map data unavailable</strong>
              <span>Start the local cadastral tile service, then reload the map.</span>
            </div>}
          </div>
          <div className="gis-inspector" aria-live="polite">
            {selection ? (
              <div className="gis-inspector-content">
                <div className="gis-inspector-heading">
                  <div>
                    <h3>{selection.label || 'Source polygon'}</h3>
                    <p>{selection.category || 'Category not provided'} · Unverified source record</p>
                  </div>
                  <button type="button" className="gis-button" onClick={() => setSelection(null)}>Clear selection</button>
                </div>
                <dl className="gis-record-grid">
                  {[
                    ['Old survey number', selection.survey],
                    ['Hissa number', selection.hissa],
                    ['Source label', selection.label],
                    ['KGIS village code', selection.villageCode],
                    ['LGD village code', selection.lgdCode],
                    ['KGIS cadastral ID', selection.cadastralId === null ? '' : String(selection.cadastralId)],
                    ['Source Hissa category', selection.hissaCategory],
                  ].map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value || 'Not provided'}</dd></div>)}
                </dl>
              </div>
            ) : <p>Click a visible polygon at detail zoom to inspect its source fields.</p>}
            {message && <p className="gis-map-message" role="status">{message}</p>}
          </div>
          <footer className="gis-disclaimer">
            Data: <a href="https://kgis.ksrsac.in/kgis/" target="_blank" rel="noreferrer">KGISMAPS</a> ·{' '}
            <a href="https://github.com/ramSeraph/indian_cadastrals/releases/tag/karnataka" target="_blank" rel="noreferrer">Datameet / indian_cadastrals</a>.
            Generalized historical reference geometry; coverage, accuracy and legal status are not independently verified.
            Source validation labels are not EstateGuard verification. No property ownership, matching or legal clearance is established.
          </footer>
        </div>
      </div>
    </section>
  )
}
