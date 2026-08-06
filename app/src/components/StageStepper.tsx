import { STEPPER_STEPS, stepperIndex } from '../lib/progressCopy'

interface Props {
  stage: string | null | undefined
  status: string
}

export function StageStepper({ stage, status }: Props) {
  const active = stepperIndex(stage, status)
  const failed = status === 'error'
  const completed = status === 'completed' || stage === 'completed'

  return (
    <ol className="stage-stepper" aria-label="Processing stages">
      {STEPPER_STEPS.map((step, i) => {
        let state = 'upcoming'
        if (completed) {
          // All milestones finished — don't leave the last step as "6 Active / Done".
          state = 'done'
        } else if (i < active) {
          state = 'done'
        } else if (i === active) {
          state = failed ? 'failed' : 'active'
        }
        return (
          <li key={step.key} className={`stage-step stage-step-${state}`}>
            <span className="stage-step-marker" aria-hidden>
              {state === 'done' ? '✓' : i + 1}
            </span>
            <span className="stage-step-label">{step.label}</span>
          </li>
        )
      })}
    </ol>
  )
}
