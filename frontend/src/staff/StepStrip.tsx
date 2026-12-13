import type { Dashboard } from '../admin/api'
import { Link } from '../ui/router'
import { derivePipeline, type StepId, type StepState, withEvent } from './pipeline'

const STATE_WORD: Record<StepState, string> = {
  todo: 'to do',
  active: 'now',
  done: 'done',
  attention: 'needs a look',
}

/** Upload → Select → Video, each with its state. The count shows on hover. */
export function StepStrip({ data, current }: { data: Dashboard; current?: StepId }) {
  const { steps } = derivePipeline(data)
  return (
    <nav className="strip" aria-label="Steps to the video">
      <ol>
        {steps.map((step, i) => (
          <li key={step.id}>
            <Link
              to={withEvent(step.path)}
              className={`strip-step is-${step.state}`}
              aria-current={step.id === current ? 'step' : undefined}
              title={step.summary}
            >
              <span className="strip-dot" aria-hidden>
                {step.state === 'done' ? '✓' : step.state === 'attention' ? '!' : i + 1}
              </span>
              {step.label}
              <span className="sr-only">
                {' '}
                ({STATE_WORD[step.state]}: {step.summary})
              </span>
            </Link>
          </li>
        ))}
      </ol>
    </nav>
  )
}
