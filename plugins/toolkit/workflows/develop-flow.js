export const meta = {
  name: 'develop-flow',
  description: 'Work through the steps of a plan file, one developer agent per step, and run the checks of each step',
  whenToUse: 'Started by /toolkit:develop --flow, which prepares the plan and finishes the work afterwards.',
}

// args:    {root, plan, steps: [{id, title, checks: [command]}]}
// returns: {done: [{id, summary, checks: [{command, exit, tail}]}],
//           stopped: null | {id, reason: 'decision' | 'blocked' | 'check_failed', text}}
// Nobody here ticks the plan. The session that started the run does it, after it has read the diff.

const TAIL = 2000 // characters of output kept per command, because the result ends up in the main conversation

const WORK = {
  type: 'object',
  properties: {
    result: { type: 'string', enum: ['done', 'decision', 'blocked'] },
    summary: { type: 'string', description: 'What changed, in at most three sentences, with your assumptions' },
    text: { type: 'string', description: 'decision: the question, the options and your recommendation. blocked: what is in the way. done: empty' },
  },
  required: ['result', 'summary', 'text'],
}

const RUN = {
  type: 'object',
  properties: {
    checks: {
      type: 'array',
      items: {
        type: 'object',
        properties: {
          command: { type: 'string', description: 'The command, copied character for character from the list' },
          exit: { type: 'integer', description: 'Its exit code, or -1 if it was refused or did not finish' },
          tail: { type: 'string', description: 'The last 15 lines of its output, unchanged' },
        },
        required: ['command', 'exit', 'tail'],
      },
    },
  },
  required: ['checks'],
}

function problem(input) {
  if (!input || typeof input !== 'object' || Array.isArray(input)) return 'args has to be an object, not a string or a list'
  const text = (value) => typeof value === 'string' && value.trim() !== ''
  if (!text(input.root)) return 'root is missing: the directory of the repository'
  if (!text(input.plan)) return 'plan is missing: the path of the plan file'
  if (!Array.isArray(input.steps) || !input.steps.length) return 'steps is empty: there is nothing to do'
  const seen = new Set()
  for (const step of input.steps) {
    if (!step || !text(step.id) || !text(step.title)) return 'every step needs an id and a title, both as text'
    if (seen.has(step.id)) return `step ${step.id} appears twice`
    seen.add(step.id)
    if (!Array.isArray(step.checks) || !step.checks.length || !step.checks.every(text)) {
      return `step ${step.id} has no commands in checks: a step without them is for a person`
    }
  }
  return ''
}

// An exception would end the run and lose the list of finished steps, so every failure becomes a value.
async function ask(prompt, options) {
  try {
    const answer = await agent(prompt, options)
    return answer ? { answer } : { failure: 'the agent was stopped or ended with an error' }
  } catch (error) {
    return { failure: String((error && error.message) || error) }
  }
}

// Claude Code can show an agent the user's own request next to the prompt of the script, as the one that wins. In trials
// without this text, agents that should only run a few commands started to carry out the whole request.
function share(part) {
  return `Several agents carry out the user's request together, because the user chose to have it done step by step, each
step by an agent of its own. The session that started you looks after the request as a whole, and other agents do the
rest of it. You serve the request by doing your share and nothing beyond it, even where the request names more: more
would collide with the work of the others. Your share: ${part}`
}

function workPrompt(step, done, red) {
  const parts = [
    share(`step ${step.id} of the plan.`),
    `Repository: ${args.root}
Plan: ${args.plan}
Your step: ${step.id}. ${step.title}

Read the whole plan, then do step ${step.id} and nothing else. The files of the step are the ones you own. Keep to
Decisions, Assumptions, Out of scope and Notes: they hold what the user has already settled.
Do not change the plan file, not even its ticks. Do not commit.
The work tree holds uncommitted work: earlier steps, the user's own changes, and maybe a part of this step from a run
that was interrupted. Read what is there before you write, keep it, and undo your own edits only by editing.`,
  ]
  if (done.length) {
    parts.push(`These steps are finished although the plan does not show them as ticked yet:
${done.map((item) => `- ${item.id}: ${item.summary}`).join('\n')}`)
  }
  if (red) {
    parts.push(`Another agent has already worked on this step, and these checks failed after it:

${report(red)}

Find the cause and repair it in the code. Never weaken a test, a rule or a check. A command that was refused or could
not run is not yours to work around: answer blocked. If the cause lies outside of this step, answer blocked too.`)
  }
  parts.push(`Answer with
- done: the step is complete and its checks pass,
- decision: only the user can settle something that changes what they get. Do not choose for them,
- blocked: the step cannot be completed as planned.`)
  return parts.join('\n\n')
}

function checkPrompt(step) {
  return `${share('run the commands in the list below and report what happened.')}

You are measuring, not repairing: change no file, and do not judge whether a failure matters. Project instructions such as
CLAUDE.md may name other checks. The session runs those later, so leave them alone and do not report them.

Repository: ${args.root}

${step.checks.map((command, index) => `${index + 1}. <command>${command}</command>`).join('\n')}

- Run each one in its own Bash call with a timeout of 600000 ms, in this order, exactly as written between the tags. Go on
  after a failure. Run none of them twice and leave none out.
- They belong in the root of the repository. Only if your shell is somewhere else, put cd "${args.root}" && in front.
- Report every command exactly as it stands in the list, without the tags and without that cd.
- exit is the exit code of the command, whatever its output says. When Bash reports an error, it names the exit code. A
  command that does not exist ends with 127.
- Report -1 with the reason in tail for a command that was refused or did not finish. Do not try another way.`
}

const resultsOf = (command, reported) => reported.filter((item) => item.command.trim() === command.trim())

// Whatever was not reported for exactly the command in the plan counts as failed.
function compare(commands, reported) {
  return commands.map((command) => {
    const found = resultsOf(command, reported)
    if (!found.length) return { command, exit: -1, tail: 'no result was reported for this command' }
    const worst = found.find((item) => item.exit !== 0) || found[0]
    return { command, exit: worst.exit, tail: worst.tail.slice(-TAIL) }
  })
}

function report(checks) {
  return checks.map((item) => `${item.command}\nexit code ${item.exit}\n${item.tail}`).join('\n\n')
}

// A cheap agent sometimes runs other commands than those in the list, or none. That says nothing about the code, so it
// gets a second try before the step counts as failed.
async function runChecks(step, phase) {
  let run
  const name = `${step.id}. ${step.title}`
  for (const label of [`check ${name}`, `check ${name} again`]) {
    run = await ask(checkPrompt(step), { label, phase, model: 'haiku', schema: RUN })
    if (run.failure) break
    run.checks = compare(step.checks, run.answer.checks || [])
    if (run.checks.every((item) => item.exit !== -1)) break
  }
  return run
}

const wrong = problem(args)
if (wrong) throw new Error(`develop-flow: ${wrong}`)

const done = []
const stop = (step, reason, text) => {
  log(`Step ${step.id} stopped: ${reason}`)
  return { done, stopped: { id: step.id, reason, text } }
}

for (const [index, step] of args.steps.entries()) {
  const title = `${step.id}. ${step.title}`
  phase(title)
  let red = null
  let summary = ''
  let checks = []
  for (const attempt of ['work', 'repair']) {
    const work = await ask(workPrompt(step, done, red), {
      label: `${attempt} ${title}`, phase: title, agentType: 'toolkit:developer', schema: WORK,
    })
    const before = red ? `\n\nFailed checks before that:\n\n${report(red)}` : ''
    if (work.failure) return stop(step, 'blocked', `${attempt} of the step: ${work.failure}${before}`)
    if (work.answer.result !== 'done') {
      return stop(step, work.answer.result, `${work.answer.text || work.answer.summary}${before}`)
    }
    summary = summary ? `${summary} Repair: ${work.answer.summary}` : work.answer.summary

    const run = await runChecks(step, title)
    if (run.failure) return stop(step, 'blocked', `the step was worked on, but its checks did not run: ${run.failure}`)
    checks = run.checks
    red = checks.filter((item) => item.exit !== 0)
    if (!red.length) break
  }
  if (red.length) return stop(step, 'check_failed', `still red after one repair:\n\n${report(red)}`)
  done.push({ id: step.id, summary, checks })
  log(`Step ${step.id} done, ${index + 1} of ${args.steps.length}`)
}
return { done, stopped: null }
