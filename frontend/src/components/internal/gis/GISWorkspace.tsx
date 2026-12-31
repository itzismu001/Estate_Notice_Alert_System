import { useState } from 'react'
import type { FormEvent } from 'react'
import { LocateFixed, MapPinned, RefreshCw, Search, Layers, ArrowRight, LogOut } from 'lucide-react'
import CadastralMap from './CadastralMap'
import { coordinateInKarnataka, INSPECT_ZOOM, localTileUrl } from './cadastralData'
import type { ParcelDetails } from './cadastralData'
import './GISWorkspace.css'

const sourceUrl = localTileUrl(import.meta.env.DEV, window.location.hostname)

type PlaceHit = { name: string, coordinates: [number, number] }
const villageNames: string[] = ["Abachikkanahalli", "Agalakote", "Akkalenahalli Mallena - Halli", "Akkupet", "Alurdoddanahalli", "Amamikere-Vijayapura", "Anighatta", "Anneswara", "Aradeshahalli", "Arasanahalli Peddanahalli", "Arishinakunte", "Aruvanahalli", "Attibele", "Avathi", "Bachahalli", "Baladimmanahalli", "Balepura", "Bammanahalli", "Bandaramanahalli", "Bannimangala", "Bannimangala Amanikere", "Bediganahalli", "Beerasandra", "Bettakote", "Bettakote Amanikere", "Bettenahalli", "Bhatramarenahalli", "Bhattrenahalli", "Bidalapura", "Bidalapura Amanikere", "Bidalur", "Bijjawara", "Bingipura", "Binnamangala", "Bommawara", "Boodihal", "Boovanahalli", "Budanpadiya K.G", "Budigere", "Budigere Amanikere", "Bullahalli", "Byadarahalli", "Bychapura", "Byradenahalli", "Byrappanahalli", "Byrapura", "Chandenahalli", "Channahalli", "Channarayapatna", "Channarayapatna Amanikere", "Channasandra", "Chapparadahalli", "Cheemachanahalli", "Chikka Thattamangala", "Chikkachimanahalli", "Chikkagollahalli", "Chikkahosahalli (D)", "Chikkamurali", "Chikkanahalli", "Chikkannanahosahalli", "Chikkaramanahalli", "Chikkasanne", "Chikkenahalli", "Chikkobanahalli", "Chinnakempanahalli", "Chinnappanayakana Hosur", "Chowdenahalli", "Dandiganahalli", "Dasarahalli", "Devaganahalli", "Devanayakanahalli", "Devasthanada Amanikere", "Devenahalli", "Dharmapura", "Dinne Soluru", "Dinnur", "Dodda Thattamangala", "Doddacheemanahalli", "Doddagollahalli", "Doddakurubarahalli", "Doddamuddenahalli", "Doddappanahalli", "Doddasagarahalli", "Doddasanne", "Dyavarahalli", "Gaddadanagenahalli", "Gangamuttanahalli", "Gangavara Chowdappana Halli", "Gejjaguppe", "Gobbarakunte", "Gokare", "Gokere Bachenahalli", "Gollahalli", "Gonur", "Gopasandra", "Gudla Muddenahalli", "Guduvanahalli", "Gullobanahalli", "Gummanahalli", "Gundlahalli", "Gururayana Hosur", "Guttahalli", "Haliyur (D)", "Handrahalli", "Haradipura", "Haralur", "Haralur Nagenahalli", "Harohalli", "Hegganahalli", "Hire Amanikere", "Hiriganahalli", "Holerahalli", "Hosahalli", "Hosahudya", "Hosathota", "Hurlagurki", "Hyadala", "Ibasapura", "Ilathore", "Indrasanahalli", "Irigenahalli", "Jalige", "Jogahalli", "Jonnahalli", "Juttanahalli", "Jyothipuraa", "Kachipura", "Kaggalahalli", "Kamenahalli", "Kannamangala", "Karahalli", "Karahalli Amanikere", "Kasaba Devanahalli", "Kasba Plantation", "Kavadedasarahalli", "Kempalingapura", "Kempathimmanahalli", "Kodagurki", "Kodimanchenahalli", "Koira", "Koira Hosur", "Kokkarepadiya", "Kommasandra", "Konaginabele", "Kondenahalli", "Koramangala", "Kotnathevaru", "Kottigethimmanahalli", "Kundana", "Kurubarakunte", "Lakshmipura", "Lalagondanahalli", "Lingadeeragollahalli", "Maligenahalli", "Mallenahalli", "Mallepura", "Mandibele", "Mangasandra", "Mangondanahalli", "Maradiane", "Maragondanahalli", "Mattabaralu", "Mayasandra", "Meesaganahalli", "Moodiganahalli", "Muddanayakanahalli", "Muddenahalli", "Mudugurki", "Mulli Amanikere", "Nagamangala", "Naganayakanahalli", "Nagenahalli", "Nallappanahalli", "Nallur", "Nallur Amari", "Narayanapura", "Neeleri", "Neraganahalli", "P Ranganathpura", "Palya", "Pandithapura", "Papanahalli", "Polanahalli", "Prasannahalli", "Pujanahalli", "Pura", "Rabbanahalli", "Ramanathapura", "Ranganathapura", "Rayasandra", "Reddihalli", "Sadahalli", "Sambaragiddada Kavalu", "Sanne Amanikere", "Savakanahalli", "Seekayanahalli", "Setterahalli", "Shanappanahalli", "Shatakuntanahalli", "Shettahalli", "Singawara", "Singrahalli", "Solur", "Somathanahalli", "Sonnenahalli", "Southegowdanahalli", "Srothreyathellohalli", "Sulakunte", "Sunnagatta", "Thammenahalli", "Thatamachanahalli Amanikere", "Thellohalli Agrahara", "Thimmahalli", "Thimmanahalli", "Thimmegowdana Hosahalli", "Thindlu", "Thylagere", "Udayagiri", "Uganavadi", "Upparahalli", "Vaderahalli", "Vajarahalli", "Varadenahalli", "Venkatagirikote", "Venkatapura", "Venkatenahalli", "Vijaypura", "Vishwanathapura", "Yaleyur", "Yaluvahalli", "Yambarahalli", "Yarrappanahalli (D)", "Yerrappanahalli", "Yerthiganahalli"]
const resultsCache = new Map<string, PlaceHit[]>()
let lastRequest = 0

function PlaceSearch({ move, ready }: {
  move: (coordinates: [number, number]) => void
  ready: boolean
}) {
  const [query, change] = useState('')
  const [hits, show] = useState<PlaceHit[]>([])
  const [note, report] = useState('')
  const [busy, pending] = useState(false)
  const term = query.trim().toLowerCase()
  const suggestions = term.length < 2 ? [] : villageNames.filter(n => n.toLowerCase().includes(term)).slice(0, 6)
  async function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || term.length < 2) return
    show([])
    report('')
    const key = term.replace(/\s+/g, ' ')
    const cached = resultsCache.get(key)
    if (cached) { show(cached); return }
    if (Date.now() - lastRequest < 1200) { report('Wait a moment and search again.'); return }
    pending(true)
    try {
      const config = await fetch('/estate-search.json', {cache:'no-store'})
      const endpoint = config.ok && config.headers.get('content-type')?.includes('application/json')
        ? (await config.json()).endpoint : 'https://nominatim.openstreetmap.org/search'
      const url = new URL(endpoint, window.location.origin)
      url.search = new URLSearchParams({
        q: /karnataka/i.test(key) ? key : key + ', Karnataka',
        format:'jsonv2', countrycodes:'in', limit:'8', addressdetails:'1',
        viewbox:'74.085509,18.477605,78.587788,11.607915', bounded:'1',
        'accept-language':'en',
      }).toString()
      if (Date.now() - lastRequest < 1200) { report('Please try again shortly.'); return }
      lastRequest = Date.now()
      const response = await fetch(url, {signal:AbortSignal.timeout(12000), credentials:'omit', referrerPolicy:'origin'})
      if (!response.ok) throw new Error()
      const rows = await response.json()
      if (!Array.isArray(rows)) throw new Error()
      const found: PlaceHit[] = []
      for (const row of rows) {
        if (row.address?.['ISO3166-2-lvl4'] !== 'IN-KA' && row.address?.state !== 'Karnataka') continue
        const coordinates = coordinateInKarnataka(String(row.lat), String(row.lon))
        if (coordinates && typeof row.display_name === 'string') found.push({name:row.display_name, coordinates})
      }
      if (!found.length) report('No matching place. Try adding the taluk or district.')
      else {
        if (resultsCache.size >= 100) resultsCache.clear()
        resultsCache.set(key, found)
        show(found)
      }
    } catch { report('Location service unavailable. Try coordinates below.') }
    finally { pending(false) }
  }
  return <form className="gis-sidebar-section" onSubmit={search}>
    <h3><Search size={17} /> Search location</h3>
    <label className="gis-field">Village, locality or city
      <input type="search" list="eg-villages" value={query} disabled={busy}
        placeholder="e.g. Nagenahalli, Devanahalli" maxLength={120}
        onChange={e => {change(e.target.value); show([]); report('')}} />
    </label>
    <datalist id="eg-villages">{suggestions.map(n => <option key={n} value={n + ', Devanahalli, Bengaluru Rural'} />)}</datalist>
    <button className="gis-button gis-primary" disabled={busy || term.length < 2 || !ready}>
      {busy ? 'Searching…' : 'Search'}
    </button>
    <small>Public place names only. Search sends text to Nominatim · <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a></small>
    <div role="status">{note || (hits.length ? 'Choose a location to move the map' : '')}</div>
    {hits.map((h,i) => <button key={i} type="button" className="gis-button" disabled={!ready}
      style={{textAlign:'left',whiteSpace:'normal',overflowWrap:'anywhere',lineHeight:1.5}}
      onClick={() => move(h.coordinates)}>{h.name}</button>)}
  </form>
}

function PointActions({ point }: { point: string }) {
  const [feedback, setFeedback] = useState('')
  async function copy() {
    try {
      await navigator.clipboard.writeText(point)
      setFeedback('Copied')
    } catch {
      setFeedback('Select the coordinates above to copy manually.')
    }
  }
  return <div className="eg-point">
    <span>Clicked coordinates</span><code>{point}</code>
    <div className="gis-actions">
      <button type="button" className="gis-button" onClick={copy}>Copy</button>
      <a className="gis-button gis-primary" target="_blank" rel="noreferrer"
        href={'https://www.google.com/maps/search/?api=1&query=' + encodeURIComponent(point)}>Google Maps ↗</a>
    </div>
    {feedback && <small role="status">{feedback}</small>}
  </div>
}

export default function GISWorkspace({ onOpenAlerts, onLogout, loggingOut }: {
  onOpenAlerts: () => void
  onLogout: () => void
  loggingOut: boolean
}) {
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

  const [tools, setTools] = useState(false)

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
    setTools(false)
    setLocation(previous => ({ coordinates, revision: (previous?.revision ?? 0) + 1 }))
  }

  return (
    <section className="gis-workspace"
      onKeyDown={event => {
        if (event.key === 'Escape') {
          if (tools) setTools(false)
        }
      }} aria-label="GIS property mapping">
      <header className="gis-toolbar">
        <div>
          <h2><MapPinned size={22} aria-hidden="true" /> EstateGuard · Karnataka</h2>
          <p>Survey & Hissa explorer</p>
        </div>
        <div className="gis-actions">
          <button type="button" className="gis-button" aria-expanded={tools}
            onClick={() => setTools(!tools)}>
            <Search size={16} /> {tools ? 'Close tools' : 'Search location'}
          </button>
          <button type="button" className="gis-button" disabled={!sourceUrl || status !== 'ready'}
            onClick={() => { setSelection(null); setMessage(''); setFitRevision(value => value + 1) }}>
            <LocateFixed size={17} aria-hidden="true" /> Reset view
          </button>
          <button type="button" className="gis-button" disabled={!sourceUrl}
            onClick={retry}><RefreshCw size={16} aria-hidden="true" /> Reload map</button>
          <button type="button" className="gis-button gis-enter" onClick={onOpenAlerts}>
            Estate Alert System <ArrowRight size={16} />
          </button>
          <button type="button" className="gis-button" onClick={onLogout} disabled={loggingOut}>
            <LogOut size={16} /> {loggingOut ? 'Signing out…' : 'Sign out'}
          </button>
        </div>
      </header>

      <div className="gis-layout">
        <aside hidden={!tools} className="gis-sidebar-panel" aria-label="Map controls and selected record">
          <PlaceSearch ready={!!sourceUrl && status === 'ready'} move={coordinates => {
            setSelection(null)
            setMessage('')
            setLocationError('')
            setLatitude(String(coordinates[1]))
            setLongitude(String(coordinates[0]))
            setLocation(previous => ({ coordinates, revision: (previous?.revision ?? 0) + 1 }))
            setTools(false)
          }} />
          <section className="gis-sidebar-section">
            <h3><Layers size={17} aria-hidden="true" /> Map layers</h3>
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
            <span role="status">{!sourceUrl ? 'Offline' : status === 'ready' ? `Zoom ${zoom.toFixed(1)}` : status}</span>
            <strong>KGIS · Karnataka</strong>
            <span className="gis-reference-label">Reference only</span>
          </div>
          <div className="gis-map-frame">
            {sourceUrl ? (
              <CadastralMap key={revision} url={sourceUrl} labels={labels} fitRevision={fitRevision}
                location={location} selection={selection} onSelect={value => { setSelection(value); if (value) setTools(false) }} onStatus={setStatus}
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
          <div hidden={tools || (!selection && !message)} className="gis-inspector" aria-live="polite">
            {selection ? (
              <div className="gis-inspector-content">
                <div className="gis-inspector-heading">
                  <div>
                    <small>PROPERTY DETAILS</small>
                    <h3>{selection.category === 'Parcel' ? 'Survey ' : ''}{selection.label || selection.survey || 'Source polygon'}</h3>
                    <p>{selection.category || 'Category not provided'} · Unverified source record</p>
                  </div>
                  <button type="button" className="gis-button" onClick={() => { setSelection(null); setMessage('') }}>Close</button>
                </div>
                <h4>Location · Karnataka</h4>
                <dl className="eg-location">
                  {Object.entries(selection.address ?? {}).map(([field, value]) =>
                    <div key={field}><dt>{field}</dt><dd>{value || 'Unavailable'}</dd></div>)}
                </dl>
                <section className="eg-nearby">
                  <strong>Nearby map labels</strong>
                  {Object.entries(selection.nearby ?? {}).map(([kind, value]) =>
                    <p key={kind}>{kind} · {value}</p>)}
                  <p>{Object.keys(selection.nearby ?? {}).length
                    ? 'Distance to a loaded place label. Parcel location is unconfirmed.'
                    : 'No nearby village or locality labels in loaded tiles.'}</p>
                </section>
                <h4>Survey record</h4>
                <dl className="gis-record-grid">
                  {[
                    ['Old survey number', selection.survey],
                    ['Hissa number', selection.hissa],
                    ['Source label', selection.label],
                    ['KGIS village code', selection.villageCode],
                    ['LGD village code', selection.lgdCode],
                    ['KGIS cadastral ID', selection.cadastralId === null ? '' : String(selection.cadastralId)],
                    ['Source Hissa category', selection.hissaCategory],
                    ['Object ID', String(selection.objectId ?? '')],
                  ].map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value || 'Not provided'}</dd></div>)}
                </dl>
                {selection.point && <PointActions key={selection.point} point={selection.point} />}
              </div>
            ) : <p><button type="button" className="gis-button" onClick={() => setMessage('')}>Dismiss</button></p>}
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
