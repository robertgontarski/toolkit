// Runs a workflow script outside Claude Code. Agents are replaced by prepared answers, so that every branch can be
// tested without paying for one.
//
//   node flow_harness.mjs <script>   with {"args": ..., "answers": [...]} on stdin
//
// Each call of agent() takes the next answer: a value, null, or {"throw": "message"}. Prints {meta, calls, phases, logs}
// with either `result` or `error`. The phases of a call are those announced before it.

import { readFileSync } from 'node:fs'

const [, header, body] = readFileSync(process.argv[2], 'utf8').match(/^export const meta = (\{[\s\S]*?\n\})\n([\s\S]*)$/)
const { args, answers } = JSON.parse(readFileSync(0, 'utf8'))
const out = { meta: new Function(`return ${header}`)(), calls: [], phases: [], logs: [] }

const agent = async (prompt, options) => {
  out.calls.push({ prompt, options, phases: [...out.phases] })
  if (out.calls.length > answers.length) throw new Error('the harness has no answer left')
  const answer = answers[out.calls.length - 1]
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
const names = ['agent', 'phase', 'log', 'args', 'Date', 'Math', 'process', 'require', 'fetch']
try {
  const run = new AsyncFunction(...names, body)
  out.result = await run(agent, (title) => out.phases.push(title), (line) => out.logs.push(line), args, NoClock, NoRandom)
} catch (error) {
  out.error = error.message
}
console.log(JSON.stringify(out))
