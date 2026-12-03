/** Record runner calls and seed responses without executing agents or inventing artifacts. */
export function createWorkflowRuntime({ setup, staged, respond = async () => undefined }) {
  const calls = []
  const events = []
  const phases = []
  const logs = []

  async function agent(prompt, options) {
    const call = { prompt, options }
    calls.push(call)
    events.push(`start:${options.label}`)
    const result = options.label === 'read-evals' ? setup
      : options.label === 'stage-fixtures' ? staged
        : await respond(call)
    events.push(`done:${options.label}`)
    return result
  }

  async function pipeline(items, ...stages) {
    return Promise.all(items.map(async item => {
      let result = item
      for (const stage of stages) result = await stage(result, item)
      return result
    }))
  }

  async function parallel(callbacks) {
    return Promise.all(callbacks.map(callback => callback()))
  }

  return {
    agent, pipeline, parallel,
    phase: value => phases.push(value),
    log: value => logs.push(value),
    calls, events, phases, logs,
  }
}
