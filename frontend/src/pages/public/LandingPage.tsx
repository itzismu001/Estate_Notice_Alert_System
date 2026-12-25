import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  ShieldCheck,
  Newspaper,
  ScanText,
  MapPin,
  Bell,
  CheckCircle2,
  Building2,
  Search,
  Menu,
  X,
  ChevronDown,
} from 'lucide-react'

import logo from '../../assets/estateguard-logo.png'
import NewspaperLens from './NewspaperLens'

const features = [
  {
    icon: Newspaper,
    title: 'Newspaper monitoring',
    description: 'Discover relevant property notices from monitored newspaper sources and digital publications.',
  },
  {
    icon: ScanText,
    title: 'Intelligent notice extraction',
    description: 'Extract property identifiers, survey numbers and location information using OCR and notice processing.',
  },
  {
    icon: MapPin,
    title: 'Property matching',
    description: 'Compare extracted information against registered property records and identify potential matches.',
  },
  {
    icon: ShieldCheck,
    title: 'Human verification',
    description: 'Review original evidence, resolve discrepancies and verify property matches before generating alerts.',
  },
  {
    icon: Bell,
    title: 'Company alerts',
    description: 'View verified property-related alerts and monitor their status in a dedicated workspace.',
  },
  {
    icon: Building2,
    title: 'Portfolio management',
    description: 'Manage companies, registered properties, supporting documents and authorized contacts.',
  },
]

const faqs = [
  {
    question: 'What is EstateGuard?',
    answer: 'EstateGuard is a property notice monitoring platform that helps organizations identify, review and track potentially relevant public notices.',
  },
  {
    question: 'How does EstateGuard find property notices?',
    answer: 'The platform processes newspaper PDFs using text extraction and OCR, identifies property-related information and compares it against registered properties.',
  },
  {
    question: 'Does EstateGuard automatically confirm property matches?',
    answer: 'Potential matches are evaluated using available evidence. Unresolved conflicts require further review before alerts can be generated.',
  },
  {
    question: 'Does EstateGuard guarantee legal clearance?',
    answer: 'No. EstateGuard supports property monitoring and risk awareness. It does not replace legal advice, due diligence or official property verification.',
  },
  {
    question: 'Can I register for an account?',
    answer: 'The current workspace is available to authorized internal users. Account registration is invitation-based.',
  },
]

const navigation = [
  ['Features', '#features'],
  ['How it works', '#how-it-works'],
  ['Who it serves', '#solutions'],
  ['FAQ', '#faq'],
]

import MonitoringJourney from './MonitoringJourney'
import './LandingPage.css'
import './LandingPalette.css'

export default function LandingPage() {
  const [menuOpen, setMenuOpen] = useState(false)

  return (
    <div className="eglp" id="top">

      <div className="eglp-masthead">

        <header className="eglp-header">
          <nav className="eglp-nav" aria-label="Main navigation">

            <a href="#top" aria-label="EstateGuard home">
              <img src={logo} alt="EstateGuard" />
            </a>

            <div className="eglp-nav-links">
              {navigation.map(([label, href]) => (
                <a key={href} href={href}>{label}</a>
              ))}
            </div>

            <Link to="/login" className="eglp-button eglp-nav-login">
              Sign in <ArrowRight size={17} />
            </Link>

            <button
              type="button"
              className="eglp-menu-button"
              aria-label={menuOpen ? 'Close menu' : 'Open menu'}
              aria-expanded={menuOpen}
              onClick={() => setMenuOpen(!menuOpen)}
            >
              {menuOpen ? <X /> : <Menu />}
            </button>

          </nav>

          {menuOpen && (
            <div className="eglp-mobile-nav">
              {navigation.map(([label, href]) => (
                <a
                  key={href}
                  href={href}
                  onClick={() => setMenuOpen(false)}
                >
                  {label}
                </a>
              ))}

              <Link to="/login" className="eglp-button">
                Sign in
              </Link>
            </div>
          )}

        </header>

        <main>
          <section className="eglp-container eglp-hero">

            <div className="eglp-hero-content">

              <div className="eglp-eyebrow">
                <ShieldCheck size={17} />
                Intelligent property protection
              </div>

              <h1>
                Protect what
                <br />
                <span>you have built.</span>
              </h1>

              <p>
                Discover potentially relevant property notices, examine
                original evidence and manage your property portfolio
                with greater confidence.
              </p>

              <div className="eglp-actions">
                <Link to="/login" className="eglp-button">
                  Sign in <ArrowRight size={19} />
                </Link>

                <a href="#how-it-works" className="eglp-button-secondary">
                  Explore platform
                </a>
              </div>

              <div className="eglp-hero-benefits">
                <span>
                  <CheckCircle2 size={17} /> Evidence-based review
                </span>
                <span>
                  <CheckCircle2 size={17} /> Secure workspace
                </span>
              </div>

            </div>

            <NewspaperLens />

          </section>
        </main>

      </div>

      <section id="features" className="eglp-features eglp-section">

        <div className="eglp-container">

          <div className="eglp-section-heading">
            <h2>
              Property intelligence.
              <br />
              <span>All in one place.</span>
            </h2>

            <p>
              Bring your registered properties, public notices and
              verification workflows together.
            </p>
          </div>

          <div className="eglp-feature-grid">
            {features.map(({ icon: Icon, title, description }) => (
              <article className="eglp-feature-card" key={title}>

                <div className="eglp-feature-icon">
                  <Icon size={25} />
                </div>

                <h3>{title}</h3>
                <p>{description}</p>

              </article>
            ))}
          </div>

        </div>

      </section>

      <section id="how-it-works" className="eglp-section">

        <div className="eglp-container">

          <div className="eglp-section-heading">
            <h2>From notice to informed decision.</h2>
            <p>A structured, evidence-led monitoring process.</p>
          </div>

          <MonitoringJourney />

        </div>

      </section>

      <section id="solutions" className="eglp-section eglp-solutions">

        <div className="eglp-container eglp-solutions-panel">

          <div>
            <h2>Built for the people who protect property.</h2>

            <p>
              A unified workspace for property portfolios,
              monitoring operations and evidence verification.
            </p>
          </div>

          <div className="eglp-audience-list">

            {[
              {
                icon: Building2,
                title: 'Real estate developers',
                text: 'Monitor land and development portfolios.',
              },
              {
                icon: MapPin,
                title: 'Property owners',
                text: 'Identify potentially relevant public notices.',
              },
              {
                icon: Search,
                title: 'Legal and compliance teams',
                text: 'Inspect notice evidence and review decisions.',
              },
            ].map(({ icon: Icon, title, text }) => (
              <article key={title} className="eglp-audience-card">

                <Icon size={26} />

                <div>
                  <h3>{title}</h3>
                  <p>{text}</p>
                </div>

              </article>
            ))}

          </div>

        </div>

      </section>

      <section id="faq" className="eglp-section">

        <div className="eglp-faq-container">

          <div className="eglp-section-heading">
            <h2>Frequently asked questions.</h2>
          </div>

          {faqs.map(({ question, answer }) => (
            <details className="eglp-faq" key={question}>

              <summary>
                {question}
                <ChevronDown size={20} />
              </summary>

              <p>{answer}</p>

            </details>
          ))}

        </div>

      </section>

      <section className="eglp-container eglp-cta">

        <ShieldCheck size={38} />

        <h2>Monitor with greater confidence.</h2>

        <p>
          Your properties. Your evidence. One intelligent workspace.
        </p>

        <Link to="/login" className="eglp-button">
          Access EstateGuard <ArrowRight size={19} />
        </Link>

      </section>

      <footer className="eglp-footer">

        <div className="eglp-container">

          <div className="eglp-footer-top">
            <img src={logo} alt="EstateGuard" />

            <div>
              {navigation.map(([label, href]) => (
                <a key={href} href={href}>{label}</a>
              ))}
            </div>

          </div>

          <div className="eglp-footer-bottom">
            <p>© {new Date().getFullYear()} EstateGuard.</p>

            <p>
              Absence of alerts does not establish legal clearance.
            </p>
          </div>

        </div>

      </footer>

    </div>
  )
}
