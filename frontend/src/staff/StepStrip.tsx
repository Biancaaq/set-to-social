import type { Dashboard } from '../admin/api'
import { PillLink } from '../ui/Pill'
import { Link } from '../ui/router'
import { derivePipeline, type StepId, type StepState, withEvent } from './pipeline'

const STATE_WORD: Record<StepState, string> = {
  todo: 'to do',
  active: 'now',
  done: 'done',
  attention: 'needs a look',
}

/** Upload → Sync → Select → Video, with each step's state and a link to the next one. */
export function StepStrip({ data, current }: { data: Dashboard; current: StepId }) {
  const { steps, next } = derivePipeline(data)
  return (
    <section className="wrap strip" aria-label="Steps to the video">
      <ol className="strip-steps">
        {steps.map((step, i) => (
          <li key={step.id}>
            <Link
              to={withEvent(step.path)}
              className={`strip-step is-${step.state}`}
              aria-current={step.id === current ? 'step' : undefined}
            >
              <span className="strip-dot" aria-hidden>
                {step.state === 'done' ? '✓' : step.state === 'attention' ? '!' : i + 1}
              </span>
              <span className="strip-text">
                <strong>
                  {step.label}
                  <span className="sr-only"> ({STATE_WORD[step.state]})</span>
                </strong>
                <small>{step.summary}</small>
              </span>
            </Link>
          </li>
        ))}
      </ol>
      {next.step !== current && (
        <p className="strip-next">
          <span>{next.text}</span>
          <PillLink to={withEvent(next.path)} size="sm" variant="violet">
            Next: {next.label}
          </PillLink>
        </p>
      )}
    </section>
  )
}
