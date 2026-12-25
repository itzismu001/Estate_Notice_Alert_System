import { useEffect, useRef, useState } from 'react'
import type {
  KeyboardEvent,
  PointerEvent,
} from 'react'
import { Search, ScanText } from 'lucide-react'

import estateImage from '../../assets/estate-login-hd.webp'
import './NewspaperLens.css'

function Newspaper({ width }: { width: number }) {
  return (
    <div
      className="egpaper-sheet"
      style={{ fontSize: `${width / 40}px` }}
    >
      <div className="egpaper-edition">
        <span>DEMONSTRATION EDITION</span>
        <span>ESTATEGUARD</span>
      </div>

      <h2>The Property Chronicle</h2>

      <div className="egpaper-subheading">
        PROPERTY NEWS & PUBLIC NOTICES
      </div>

      <div className="egpaper-columns">

        <div>
          <h3>Property information and public notices</h3>

          <img
            src={estateImage}
            alt=""
            className="egpaper-photo"
          />

          <p>
            Public notices may contain information regarding
            property transactions, ownership claims and
            registered land identifiers.
          </p>

          <p>
            Educational example demonstrating how property
            details can be identified and reviewed.
          </p>

          <h4>Property records</h4>

          <p>
            Survey numbers, location information and property
            identification records support evidence comparison.
          </p>
        </div>

        <div>

          <div className="egpaper-notice">

            <h3>PUBLIC NOTICE</h3>

            <p>Synthetic property example for demonstration only.</p>

            <div className="egpaper-highlight">
              Survey No. 124/2
            </div>

            <p><strong>Village:</strong> Demo Village</p>
            <p><strong>Khata No:</strong> DEMO-456</p>
            <p><strong>District:</strong> Bengaluru Rural</p>

            <p>
              This fictional notice is provided solely
              to demonstrate property notice extraction.
            </p>

          </div>

          <h4>Notice information</h4>

          <p>
            Extracted property identifiers require comparison
            against registered records and original evidence.
          </p>

        </div>

      </div>

      <div className="egpaper-disclaimer">
        FICTIONAL NEWSPAPER • NOT A LEGAL PUBLICATION
      </div>
    </div>
  )
}

export default function NewspaperLens() {
  const paperRef = useRef<HTMLDivElement>(null)

  const [size, setSize] = useState({
    width: 360,
    height: 450,
  })

  const [point, setPoint] = useState({
    x: 0.73,
    y: 0.48,
  })

  const [zoom, setZoom] = useState(2)

  useEffect(() => {
    const element = paperRef.current

    if (!element) return

    const observer = new ResizeObserver(([entry]) => {
      setSize({
        width: entry.contentRect.width,
        height: entry.contentRect.height,
      })
    })

    observer.observe(element)

    return () => observer.disconnect()
  }, [])

  function moveLens(event: PointerEvent<HTMLDivElement>) {
    const rect = event.currentTarget.getBoundingClientRect()

    setPoint({
      x: Math.max(0, Math.min(1,
        (event.clientX - rect.left) / rect.width
      )),
      y: Math.max(0, Math.min(1,
        (event.clientY - rect.top) / rect.height
      )),
    })
  }

  function keyboardMove(event: KeyboardEvent<HTMLDivElement>) {
    const directions: Record<string, [number, number]> = {
      ArrowLeft: [-0.04, 0],
      ArrowRight: [0.04, 0],
      ArrowUp: [0, -0.04],
      ArrowDown: [0, 0.04],
    }

    const direction = directions[event.key]

    if (!direction) return

    event.preventDefault()

    setPoint(previous => ({
      x: Math.max(0, Math.min(1, previous.x + direction[0])),
      y: Math.max(0, Math.min(1, previous.y + direction[1])),
    }))
  }

  const diameter = Math.min(160, size.width * 0.42)

  const x = point.x * size.width
  const y = point.y * size.height

  return (
    <div className="egpaper-scene">

      <div className="egpaper-ambient-light" />

      <div className="egpaper-preview-label">
        <ScanText size={17} />
        Interactive notice preview
      </div>

      <div className="egpaper-stack">

        <div
          ref={paperRef}
          className="egpaper-front"
          role="group"
          tabIndex={0}
          aria-label="Newspaper magnifier. Move the pointer or use arrow keys."
          onPointerMove={event => {
            if (event.pointerType !== 'touch') moveLens(event)
          }}
          onPointerDown={moveLens}
          onKeyDown={keyboardMove}
        >

          <Newspaper width={size.width} />

          <div
            className="egpaper-lens"
            aria-hidden="true"
            style={{
              left: x,
              top: y,
              width: diameter,
              height: diameter,
            }}
          >
            <div className="egpaper-lens-glass">
              <div
                className="egpaper-zoom-content"
                style={{
                  width: size.width,
                  height: size.height,
                  transform: `translate(
                    ${diameter / 2 - x * zoom}px,
                    ${diameter / 2 - y * zoom}px
                  ) scale(${zoom})`,
                }}
              >
                <Newspaper width={size.width} />
              </div>
            </div>
          </div>

        </div>

      </div>

      <div className="egpaper-controls">

        <button
          type="button"
          onClick={() => setPoint({ x: 0.73, y: 0.48 })}
        >
          <Search size={16} />
          Inspect notice
        </button>

        <label className="egpaper-zoom-control">
          Zoom {zoom.toFixed(1)}×
          <input
            type="range"
            min="1.5"
            max="3"
            step="0.1"
            value={zoom}
            onChange={event => setZoom(Number(event.target.value))}
          />
        </label>

      </div>

      <p className="egpaper-instruction">
        Move your cursor or tap the newspaper to inspect its details.
      </p>

    </div>
  )
}
