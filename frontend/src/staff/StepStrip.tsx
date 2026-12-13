import type { Dashboard } from '../admin/api'
import { Link } from '../ui/router'
import { derivePipeline, STEP_PATHS, type Step, type StepId, type StepState, withEvent } from './pipeline'

const STATE_WORD: Record<StepState, string> = {
  todo: 'to do',
  active: 'now',
  done: 'done',
  attention: 'needs a look',
}

const WORKFLOW: ReadonlyArray<Pick<Step, 'id' | 'label' | 'path'>> = [
  { id: 'upload', label: 'Upload', path: STEP_PATHS.upload },
  { id: 'select', label: 'Choose', path: STEP_PATHS.select },
  { id: 'video', label: 'Video', path: STEP_PATHS.video },
]

export function StepStrip({ data, current, path, event, showSteps, showEvent = true }: {
  data?: Dashboard | null
  current?: StepId
  path: string
  event: string
  showSteps: boolean
  showEvent?: boolean
}) {
  const available = data ? derivePipeline(data).steps : []
  return (
    <nav className="strip" aria-label="Workflow">
      <ol>
        {showEvent && <li>
          <Link to={withEvent('/staff', event)} className="strip-step" aria-current={path === '/staff' ? 'page' : undefined}>
            Event
          </Link>
        </li>}
        {showSteps && WORKFLOW.map((step, index) => {
          const info = available.find(({ id }) => id === step.id)
          return (
            <li key={step.id}>
              <Link
                to={withEvent(step.path, event)}
                className={info ? `strip-step is-${info.state}` : 'strip-step'}
                aria-current={path === step.path || step.id === current ? 'step' : undefined}
                title={info?.summary}
              >
                <span className="strip-dot" aria-hidden="true">
                  {info?.state === 'done' ? '\u2713' : info?.state === 'attention' ? '!' : index + 1}
                </span>
                {step.label}
                {info && <span className="sr-only"> ({STATE_WORD[info.state]}: {info.summary})</span>}
              </Link>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
