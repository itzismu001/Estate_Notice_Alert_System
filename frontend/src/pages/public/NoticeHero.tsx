import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowDown, ArrowUpRight, Pause, Play } from 'lucide-react'
import { Button } from '@astryxdesign/core/Button'
import '@astryxdesign/core/astryx.css'
import '@astryxdesign/theme-neutral/theme.css'
import '@fontsource/instrument-serif/400.css'
import '@fontsource/instrument-serif/400-italic.css'
import '@fontsource/manrope/400.css'
import '@fontsource/manrope/600.css'
import './NoticeHero.css'

const assets = import.meta.env.BASE_URL + 'estateguard-hd/'

export default function NoticeHero() {
  const [paused, setPaused] = useState(false)

  return (
    <div className="eglp-masthead eg-graphite" data-astryx-theme="neutral">
      <div className="ei-image" aria-hidden="true">
        <img
          src={assets + 'notice-graphite.webp'}
          alt=""
          fetchPriority="high"
          decoding="async"
          className={paused ? 'ei-paused' : undefined}
        />
      </div>

      <nav className="ei-nav" aria-label="Main">
        <Link className="ei-brand" to="/" aria-label="EstateGuard home">
          <svg width="44" height="56" viewBox="0 0 50 64" fill="none" stroke="currentColor" strokeWidth="3" aria-hidden="true">
            <path d="M3 12L25 2L47 12V31Q45 48 25 60Q5 48 3 31Z M11 30L25 18L39 30M17 26V40H33V26" />
          </svg>
          EstateGuard
        </Link>
        <div className="ei-nav-links">
          <a href="#solutions">Platform</a>
          <a href="#how-it-works">How it works</a>
        </div>
        <Button className="ei-sign-in" label="Sign in"
          href="/login" as={Link} variant="secondary" size="lg"
          endContent={<ArrowUpRight size={17} aria-hidden="true" />} />
      </nav>

      <main className="ei-main">
        <h1>Every notice.<br />Every property.<br /><span className="ei-headline-close">In focus.</span></h1>
        <p>Monitor public notices, match property records, and review evidence in one secure workspace.</p>
        <div className="ei-actions">
          <Button className="ei-open" label="Open workspace"
            href="/login" as={Link} variant="primary" size="lg"
            endContent={<ArrowUpRight size={21} aria-hidden="true" />} />
          <a href="#how-it-works">How it works <ArrowDown size={19} aria-hidden="true" /></a>
        </div>
      </main>

      <div className="ei-controls">
        <Button className="ei-motion" label={paused ? 'Play background motion' : 'Pause background motion'}
          onClick={() => setPaused(current => !current)} variant="secondary"
          isIconOnly icon={paused ? <Play size={18} aria-hidden="true" /> : <Pause size={18} aria-hidden="true" />}
        />
      </div>
    </div>
  )
}
