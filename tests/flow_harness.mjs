// Runs a workflow script outside Claude Code. Agents are replaced by prepared answers, so that every branch can be
// tested without paying for one.
//
//   node flow_harness.mjs <script>   with {"args": ..., "answers": [...] or {...}} on stdin
//
// Each call of agent() takes the next answer: a value, null, or {"throw": "message"}. The order of parallel calls is not
// fixed, so answers can also be an object with one answer per label. There {"after": "label", "answer": value} waits until
// an agent with that other label was started. Prints {meta, calls, phases, logs} with either `result` or `error`. The
// phases of a call are those announced before it.

import { readFileSync } from 'node:fs'

const [, header, body] = readFileSync(process.argv[2], 'utf8').match(/^export const meta = (\{[\s\S]*?\n\})\n([\s\S]*)$/)
const { args, answers } = JSON.parse(readFileSync(0, 'utf8'))
const out = { meta: new Function(`return ${header}`)(), calls: [], phases: [], logs: [] }

const inOrder = () => {
  if (out.calls.length > answers.length) throw new Error('the harness has no answer left')
  return answers[out.calls.length - 1]
}
const started = new Map() // label: {promise, resolve}
const start = (label) => {
  if (!started.has(label)) {
    const entry = {}
    entry.promise = new Promise((resolve) => (entry.resolve = resolve))
    started.set(label, entry)
  }
  return started.get(label)
}
const byLabel = async (label) => {
  start(label).resolve()
  if (!Object.hasOwn(answers, label)) throw new Error(`the harness has no answer for ${label}`)
  const answer = answers[label]
  if (!answer || !answer.after) return answer
  await start(answer.after).promise
  return answer.answer
}
// As in a workflow, a function that throws leaves null in the list and does not end the run.
const orNull = (promise) => promise.catch((error) => {
  out.dropped = [...(out.dropped || []), error.message]
  return null
})
const parallel = (thunks) => Promise.all(thunks.map((thunk) => orNull((async () => thunk())())))
const pipeline = (list, ...stages) =>
  Promise.all(list.map((item, index) => orNull((async () => {
    let value = item
    for (const stage of stages) value = await stage(value, item, index)
    return value
  })())))
const agent = async (prompt, options) => {
  out.calls.push({ prompt, options, phases: [...out.phases] })
  const answer = Array.isArray(answers) ? inOrder() : await byLabel(options.label)
  if (answer && answer.throw) throw new Error(answer.throw)
  return answer
}
const forbidden = (name) => () => {
  throw new Error(`${name} is not available in a workflow`)
}
class NoClock extends Date {
  constructor(...values) {
    if (!values.length) forbidden('new Date()')()
    super(...values)
  }
}
NoClock.now = forbidden('Date.now()')
const NoRandom = Object.create(Math, { random: { value: forbidden('Math.random()') } })

const AsyncFunction = (async () => {}).constructor
const names = ['agent', 'parallel', 'pipeline', 'phase', 'log', 'args', 'Date', 'Math', 'process', 'require', 'fetch']
try {
  const run = new AsyncFunction(...names, body)
  const phase = (title) => out.phases.push(title)
  const log = (line) => out.logs.push(line)
  out.result = await run(agent, parallel, pipeline, phase, log, args, NoClock, NoRandom)
} catch (error) {
  out.error = error.message
}
console.log(JSON.stringify(out))
