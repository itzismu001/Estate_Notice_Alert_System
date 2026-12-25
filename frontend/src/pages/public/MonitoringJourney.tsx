import { useState } from 'react'
import {
  FileText,
  ScanText,
  MapPin,
  ShieldCheck,
  Bell,
  ArrowRight,
  CheckCircle2,
} from 'lucide-react'

import './MonitoringJourney.css'

const stages = [
  {
    id: 'register',
    title: 'Registration',
    icon: FileText,
    description: 'EstateGuard records property identifiers and supporting documents.',
  },
  {
    id: 'extract',
    title: 'Notice extraction',
    icon: ScanText,
    description: 'Newspaper notices are processed to extract relevant property information.',
  },
  {
    id: 'match',
    title: 'Property matching',
    icon: MapPin,
    description: 'Extracted identifiers are compared with registered property records.',
  },
  {
    id: 'verify',
    title: 'Verification',
    icon: ShieldCheck,
    description: 'Authorized reviewers examine original evidence before approving a match.',
  },
  {
    id: 'notify',
    title: 'Customer alert',
    icon: Bell,
    description: 'Verified property alerts can be delivered to consented customer contacts.',
  },
] as const

type Stage = typeof stages[number]['id']

export default function MonitoringJourney() {
  const [active, setActive] = useState<Stage>('register')

  const current = stages.find(stage => stage.id === active) ?? stages[0]

  return (
    <div className="egjourney">

      <div className="egjourney-tabs" role="group" aria-label="Monitoring workflow stages">
        {stages.map(({ id, title, icon: Icon }) => (
          <button
            key={id}
            type="button"
            aria-pressed={active === id}
            onClick={() => setActive(id)}
            className={active === id ? 'active' : ''}
          >
            <Icon size={22} />
            <span>{title}</span>
          </button>
        ))}
      </div>

      <div className="egjourney-stage">

        <div className="egjourney-glow" />

        <div className="egjourney-content">
          <current.icon size={36} />

          <h3>{current.title}</h3>
          <p>{current.description}</p>

          <span className="egjourney-example-label">
            Illustrative workflow
          </span>
        </div>

        <div className="egjourney-visual" key={active}>

          {active === 'register' && (
            <div className="egjourney-document egjourney-floating">
              <FileText size={32} />

              <h4>Registered property</h4>

              <div>Property: EG-DEMO-001</div>
              <div>Survey: 124/2</div>
              <div>Khata: DEMO-456</div>

              <div className="egjourney-status">
                <CheckCircle2 size={17} />
                Example property record
              </div>
            </div>
          )}

          {active === 'extract' && (
            <div className="egjourney-document egjourney-extraction">

              <ScanText size={28} />

              <h4>Newspaper notice</h4>

              <p>Public notice — fictional example</p>

              <div className="egjourney-extracted">
                Survey No. 124/2
              </div>

              <div className="egjourney-extracted">
                Khata No. DEMO-456
              </div>

              <div className="egjourney-scan-line" />

            </div>
          )}

          {active === 'match' && (
            <div className="egjourney-matching">

              <div className="egjourney-document">
                <h4>Property record</h4>
                <div>124/2</div>
                <div>DEMO-456</div>
              </div>

              <div className="egjourney-connection">
                <ArrowRight size={27} />
              </div>

              <div className="egjourney-document">
                <h4>Notice evidence</h4>
                <div>124/2</div>
                <div>DEMO-456</div>
              </div>

              <p className="egjourney-match-note">
                Identifier comparison · Human review required
              </p>

            </div>
          )}

          {active === 'verify' && (
            <div className="egjourney-security">

              <div className="egjourney-shield">
                <ShieldCheck size={76} strokeWidth={1.4} />
              </div>

              <h4>Evidence verification</h4>

              <p>Reviewed by an authorized user</p>

              <span>Conflicting matches are blocked</span>

            </div>
          )}

          {active === 'notify' && (
            <div className="egjourney-phone">

              <div className="egjourney-phone-camera" />

              <div className="egjourney-message">

                <Bell size={24} />

                <h4>EstateGuard</h4>

                <small>Illustrative customer notification</small>

                <p>
                  A property notice associated with a verified
                  match is available for review.
                </p>

                <span>Mock delivery preview</span>

              </div>

            </div>
          )}

        </div>
      </div>
    </div>
  )
}
