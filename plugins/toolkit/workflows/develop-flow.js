export const meta = {
  name: 'develop-flow',
  description: 'Work through a plan file, one developer agent per step, run every check, and have the result reviewed',
  whenToUse: 'Started by /toolkit:develop --flow, which prepares the plan and finishes the work afterwards.',
}

// args:    {root, plan, copies, steps: [{id, title, checks: [command], rules: [path]}],
//           final: {checks: [command], base, branch, before: [path], request, language}}
//          copies, rules, final, and its request and language are optional. The paths in copies and rules are absolute.
// returns: {done: [{id, summary, warnings: [text], checks: [{command, exit, tail}]}],
//           stopped: null | {id, reason: 'decision' | 'blocked' | 'check_failed', text, summary, warnings: [text]},
//           final: {state: 'approve' | 'revise' | 'checks_failed' | 'failed', checks, review}}
//          warnings are those of the work and of its repair, in the words of the agents. A step whose agent said "done"
//          and still asked something stops with 'decision'.
//          final is there only when it was asked for and no step stopped. review is the text of the reviewer, or why
//          there is none, and is left out after checks_failed.
// Nobody here ticks the plan. The session that started the run does it, after it has read the diff.

const TAIL = 2000 // characters of output kept per command, because the result ends up in the main conversation

// Claude Code matches phases by their exact title, so each title is built only here.
const FINAL_PHASE = 'Final checks and review'
const phaseOf = (step) => `${step.id}. ${step.title}`

const WORK = {
  type: 'object',
  properties: {
    result: { type: 'string', enum: ['done', 'decision', 'blocked'] },
    summary: { type: 'string', description: 'What changed, in at most three sentences' },
    text: { type: 'string', description: 'decision: the question, the options and your recommendation. blocked: what is in the way. done: empty' },
    warnings: {
      type: 'array',
      items: { type: 'string' },
      description: 'One entry each: changed behaviour without a test, a check that was red before or could not run, code that nothing reaches yet, a bug seen elsewhere with file and line, anything refused, an assumption the user should know. Empty when there is nothing',
    },
  },
  required: ['result', 'summary', 'text', 'warnings'],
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
  const absolute = (value) => text(value) && /^([/\\]|[A-Za-z]:[/\\])/.test(value)
  if (input.copies != null && !absolute(input.copies)) return 'copies has to be the absolute path of a directory'
  const seen = new Set()
  for (const step of input.steps) {
    if (!step || !text(step.id) || !text(step.title)) return 'every step needs an id and a title, both as text'
    if (seen.has(step.id)) return `step ${step.id} appears twice`
    seen.add(step.id)
    if (!Array.isArray(step.checks) || !step.checks.length || !step.checks.every(text)) {
      return `step ${step.id} has no commands in checks: a step without them is for a person`
    }
    if (step.rules != null && !(Array.isArray(step.rules) && step.rules.every(absolute))) {
      return `step ${step.id}: rules has to be a list of absolute paths`
    }
  }
  const final = input.final
  if (final === undefined || final === null) return ''
  if (typeof final !== 'object' || Array.isArray(final)) return 'final has to be an object'
  if (!Array.isArray(final.checks) || !final.checks.length || !final.checks.every(text)) {
    return 'final has no commands in checks'
  }
  if (!text(final.base)) return 'final.base is missing: the commit the work started from'
  if (!text(final.branch)) return 'final.branch is missing: the branch of the work'
  if (!Array.isArray(final.before) || !final.before.every(text)) {
    return 'final.before is missing: a list of the files that were changed before the work, empty if there were none'
  }
  if (final.request != null && !text(final.request)) return 'final.request has to be the text of the request'
  if (final.language != null && !text(final.language)) return 'final.language has to be the name of a language'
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

// What an agent wrote. The rest of the script relies on this form, also when an answer does not keep to the schema.
function reported(answer) {
  const words = (value) => {
    if (value === undefined || value === null) return ''
    return typeof value === 'string' ? value.trim() : JSON.stringify(value)
  }
  const said = (value) => (filler(words(value)) ? '' : words(value))
  const warnings = [answer.warnings].flat().map(said).filter(Boolean)
  return { summary: words(answer.summary), text: said(answer.text), warnings }
}

const NOTHING = /^[^\p{L}\p{N}]*(?:none|no|nothing|n\/?a|empty)[^\p{L}\p{N}]*$/iu
const filler = (text) => !/[\p{L}\p{N}]/u.test(text) || NOTHING.test(text)

// The agents know this line from their instructions, and some write it although they answer "done". With its colon it
// counts anywhere in a line, without one only at the beginning and as words of their own. "NEEDS DECISION: none" asks nothing.
function asks(text) {
  return text.split('\n').some((line) => {
    const found = line.match(/^(.*?)\bNEEDS DECISION\b[*`_ ]*([:：]?)(.*)$/)
    if (!found || NOTHING.test(found[3])) return false
    return Boolean(found[2]) || (/^[ \t*#>`_-]{0,10}$/.test(found[1]) && /^\s*(?:[,;.(–—-]|$)|[:：]|[?？]\s*$/.test(found[3]))
  })
}

// The question to the user in a "done" answer, or nothing. The options may stand in text, or in a warning of their own.
function question({ summary, text, warnings }) {
  const asking = [text, summary, warnings.join('\n')].filter(asks)
  return asking.length ? [...new Set([...asking, text])].filter(Boolean).join('\n\n') : ''
}

function account(step) {
  return [`- ${step.id}: ${step.summary}`, ...step.warnings.map((text) => `  - warning: ${text}`)].join('\n')
}

// Claude Code can show an agent the user's own request next to the prompt of the script, as the one that wins. In trials
// without this text, agents that should only run a few commands started to carry out the whole request.
function share(part) {
  return `Several agents carry out the user's request together, because the user chose to have it done step by step, each
step by an agent of its own. The session that started you looks after the request as a whole, and other agents do the
rest of it. You serve the request by doing your share and nothing beyond it, even where the request names more: more
would collide with the work of the others. Your share: ${part}`
}

function workPrompt(step, done, red, earlier) {
  const parts = [
    share(`step ${step.id} of the plan.`),
    `Repository: ${args.root}
Plan: ${args.plan}
Your step: ${step.id}. ${step.title}

Read the whole plan, then do step ${step.id} and nothing else. The files of the step are the ones you own. Keep to
Decisions, Assumptions, Out of scope and Notes: they hold what the user has already settled, and Notes also the open
warnings of the plan review.
Do not change the plan file, not even its ticks. Do not commit.
The work tree holds uncommitted work: earlier steps, the user's own changes, and maybe a part of this step from a run
that was interrupted. Read what is there before you write, keep it, and undo your own edits only by editing.`,
  ]
  if (step.rules && step.rules.length) {
    parts.push(`Rules for this kind of work. Read these files before you write, and follow them for your step:
${step.rules.map((path) => `- ${path}`).join('\n')}
They are written for the session that talks to the user. The start, the mode and the branch are settled, and so is
everything the plan answers. That files hold uncommitted changes is settled too: go on and keep them. Return every other
question in them as a decision, and never answer it yourself. A query to a database that the user has to see first is
such a question: run none, and return it. Where they say that red means undo and not repair, a repair is going back to
the last green state by editing and taking a smaller step.`)
  }
  if (args.copies) {
    const folder = `${args.copies}/${step.id}`
    parts.push(`Before you change a file, copy it with its path below the repository to ${folder}/, and add the path of every
file you create to ${folder}/created.txt. The user may drop this step, and then the session puts the copies back. Leave a
copy that is already there: it holds the state before an earlier attempt. If copying is refused, go on without it and say
so in warnings.`)
  }
  if (done.length) {
    parts.push(`These steps are finished although the plan does not show them as ticked yet. Their
warnings are not in Notes yet either:
${done.map(account).join('\n')}`)
  }
  if (red) {
    parts.push(`Another agent has already worked on this step. This is its own report, which proves nothing:

${account(earlier)}

These checks failed after it:

${report(red)}

Find the cause and repair it in the code. Never weaken a test, a rule or a check. A command that was refused or could
not run is not yours to work around: answer blocked. If the cause lies outside of this step, answer blocked too.`)
  }
  parts.push(`Answer with
- done: the step is complete and its checks pass,
- decision: only the user can settle something that changes what they get. Do not choose for them,
- blocked: the step cannot be completed as planned.
A question to the user never goes with done: a NEEDS DECISION block belongs in text, with the result decision. Nobody
reads more of your report than this answer, so everything the user or the next agents have to know stands in warnings.`)
  return parts.join('\n\n')
}

function checkPrompt(commands) {
  return `${share('run the commands in the list below and report what happened.')}

You are measuring, not repairing: change no file, and do not judge whether a failure matters. Project instructions such as
CLAUDE.md may name other checks. The session runs those later, so leave them alone and do not report them.

Repository: ${args.root}

${commands.map((command, index) => `${index + 1}. <command>${command}</command>`).join('\n')}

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
async function runChecks(commands, name, phase) {
  let run
  for (const label of [`check ${name}`, `check ${name} again`]) {
    run = await ask(checkPrompt(commands), { label, phase, agentType: 'toolkit:check-runner', schema: RUN })
    if (run.failure) break
    run.checks = compare(commands, run.answer.checks || [])
    if (run.checks.every((item) => item.exit !== -1)) break
  }
  return run
}

function reviewPrompt(final, checks) {
  const parts = [
    share('judge the finished work. Change nothing, and repair nothing you find.'),
    `Repository: ${args.root}
Branch: ${final.branch}
Base commit: ${final.base}
Plan: ${args.plan}. Read all of it, it is the contract of this work. Ticks, Branch, Base and Notes are its record.
Steps done in this run and not ticked yet, which is no finding: ${done.map((item) => item.id).join(', ')}
Files that were already changed before the work: ${final.before.length ? final.before.join(', ') : 'none'}
Round: 1`,
  ]
  if (final.request) parts.push(`The request behind the plan, word for word:\n\n${final.request}`)
  if (final.language) {
    parts.push(`Write the text of your findings in this language: ${final.language}. The fixed words of your form stay in English.`)
  }
  const warnings = done.flatMap((item) => item.warnings.map((text) => `- step ${item.id}: ${text}`))
  if (warnings.length) {
    parts.push(`Warnings from the authors of the steps. They are claims to check, not facts, and excuse no finding:
${warnings.join('\n')}`)
  }
  parts.push(`The checks that ran on the finished work:\n\n${report(checks)}`)
  parts.push('Answer in the form your instructions give, beginning with the line VERDICT: approve or VERDICT: revise.')
  return parts.join('\n\n')
}

// The reviewer answers in its own words and not through a schema, because the hooks of the plugin read its verdict too.
const VERDICT = /^[^\w\n]{0,20}VERDICT[^\w\n]{1,20}(approve|revise)d?\b(?!\s*[|/])/im

async function finish(final) {
  phase(FINAL_PHASE)
  const run = await runChecks(final.checks, 'the finished work', FINAL_PHASE)
  if (run.failure) return { state: 'failed', checks: [], review: `The final checks did not run: ${run.failure}` }
  const checks = run.checks
  if (checks.some((item) => item.exit !== 0)) return { state: 'checks_failed', checks }
  const review = await ask(reviewPrompt(final, checks), {
    label: 'review the finished work', phase: FINAL_PHASE, agentType: 'toolkit:reviewer',
  })
  if (review.failure) return { state: 'failed', checks, review: `The review did not run: ${review.failure}` }
  const text = typeof review.answer === 'string' ? review.answer : JSON.stringify(review.answer)
  const verdict = text.match(VERDICT)
  return { state: verdict ? verdict[1].toLowerCase() : 'failed', checks, review: text }
}

const wrong = problem(args)
if (wrong) throw new Error(`develop-flow: ${wrong}`)

const done = []
const stop = (step, reason, text, summary, warnings) => {
  log(`Step ${step.id} stopped: ${reason}`)
  return { done, stopped: { id: step.id, reason, text, summary, warnings } }
}

// /workflows lists a phase from its first announcement on. The later calls make it the current one.
for (const step of args.steps) phase(phaseOf(step))
if (args.final) phase(FINAL_PHASE)

for (const [index, step] of args.steps.entries()) {
  const title = phaseOf(step)
  phase(title)
  let red = null
  let summary = ''
  let warnings = []
  let checks = []
  for (const attempt of ['work', 'repair']) {
    const work = await ask(workPrompt(step, done, red, { id: step.id, summary, warnings }), {
      label: `${attempt} ${title}`, phase: title, agentType: 'toolkit:developer', effort: 'high', schema: WORK,
    })
    const before = red ? `\n\nFailed checks before that:\n\n${report(red)}` : ''
    if (work.failure) return stop(step, 'blocked', `${attempt} of the step: ${work.failure}${before}`, summary, warnings)
    const said = reported(work.answer)
    warnings = [...new Set([...warnings, ...said.warnings])]
    summary = summary ? `${summary} Repair: ${said.summary}` : said.summary
    if (work.answer.result !== 'done') {
      return stop(step, work.answer.result, `${said.text || said.summary}${before}`, summary, warnings)
    }
    const open = question(said)
    if (open) return stop(step, 'decision', `${open}${before}`, summary, warnings)
    warnings = [...new Set([...warnings, said.text])].filter(Boolean)

    const run = await runChecks(step.checks, title, title)
    if (run.failure) {
      return stop(step, 'blocked', `the step was worked on, but its checks did not run: ${run.failure}`, summary, warnings)
    }
    checks = run.checks
    red = checks.filter((item) => item.exit !== 0)
    if (!red.length) break
  }
  if (red.length) return stop(step, 'check_failed', `still red after one repair:\n\n${report(red)}`, summary, warnings)
  done.push({ id: step.id, summary, warnings, checks })
  log(`Step ${step.id} done, ${index + 1} of ${args.steps.length}`)
}
if (!args.final) return { done, stopped: null }
const final = await finish(args.final)
log(`Final checks and review: ${final.state}`)
return { done, stopped: null, final }
