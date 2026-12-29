# /toolkit:design

`/toolkit:design` holds design rules for any language: where logic belongs, layers, types, names and patterns.

| Fact | Value |
| --- | --- |
| Call | `/toolkit:design` |
| Loads by itself | Yes, when you add classes or modules, move logic between them, or choose a structure or a pattern |
| Agents | None |
| Needs | Nothing besides Claude Code |
| Source | [`SKILL.md`](../../plugins/toolkit/skills/design/SKILL.md) |

## When to use it

Use it for new types and business logic, when you move logic, and when you choose a structure or a pattern.

It is not for a change inside one function, and not for visual or UI design.

## The rules

The skill for the language says how these rules look there, and it wins where the two differ. A layout that your project
already has is followed, also where these rules say otherwise.

A skill of yours can add to this one, not replace it. In `/toolkit:plan`, `/toolkit:develop`, `/toolkit:write-tests` and
the agents that write or review, yours wins where the two differ, see
[a skill about a subject](https://robertgontarski.github.io/toolkit/guides/own-skills/#a-subject).

### A better solution

- When Claude sees a better shape than the one you asked for, it gives one recommendation with what it gives and costs,
  and a second only when the choice is close, because one proposal with its price is quicker to decide than a list.
- A better shape that widens the task, such as more modules, a public interface or a new dependency, is built only after
  your yes, because how far a task reaches is your decision.
- Rules that change often, or that people who are not developers change, are proposed as constants, configuration or a
  table with validity dates, so that a new value needs no new logic.

### Layers

These are roles, not directories to create.

- A use case does one thing, it loads, calls the domain and saves, so that one operation can be read and tested as a
  whole.
- A controller, command or message handler only translates input and result, because a rule that lives only there is
  missing for every other way in.
- A repository only maps objects to rows and back and gets the time as an argument, so that no business decision and no
  clock hides in a query.
- The domain type guards its business rules and the edge checks only the format of input, because commands and queues do
  not pass through HTTP validation.
- Domain code imports no framework, HTTP or SQL client, shared code nothing from a feature, and a module uses another one
  only through what that offers, so that a change on the outside does not reach into the business rules.
- An interface marks a real boundary, such as payments, another service or the clock, because one for every type only
  adds files to open.

### Types and names

- Before a type, function or helper is added, Claude searches for one that does the job, so that two versions of one
  thing do not drift apart.
- A value becomes a value object when it has a rule, appears in two or more signatures or can be swapped with another
  argument, so that its rule stands in one place and a swap is caught.
- A value agreed at one moment, such as a delivery price, is stored as its own field, because the values it was computed
  from can change.
- One concept has one name in code, database and API, the one the business uses, so that nobody has to translate between
  them.
- A condition gets a name only when the name says more than the expression, because otherwise the reader looks up a name
  for nothing.
- A comment gives a reason, because the code already shows what it does.

### From a symptom to a pattern

Claude starts with the simplest shape that holds the rules in one place, such as a function, a `switch`, a table or an
enum with methods, because every extra type is one more place to read. It moves to separate types when that stops being
enough:

| What it sees | What it proposes |
| --- | --- |
| the same `switch` on a type or status in several places | one place that answers every question about the variant |
| variants that need their own services, have much logic or are added often | Strategy |
| types of a foreign API used in the domain | Adapter behind your own interface |
| cache, logging or retries that hide the logic or repeat | Decorator, with retries only for calls that are safe to repeat |
| one action with a growing list of consequences | Observer, after the commit |
| work that can happen later | Command, a message and a handler |
| many ordered rules that change independently | Chain of Responsibility |
| an object that is hard to create correctly | a named constructor, a factory, or a Builder in tests |
| the same few services always called together | one use case with the whole operation |
| a tree handled with special cases per level | Composite |

- A pattern is left out when there is one variant, or a function or the framework already does the job, because the
  reader would open more files to understand the same thing.
- A Singleton is never proposed, the object is created once at startup and passed in, so that a test can pass another
  one.
- Types are named after the business, such as `WeekendPricing`, not after the pattern, because the business name says
  what the type is for.

## Details it reads when needed

Nothing. The skill has no separate files. How the rules look in one language stands in the skill for that language, such
as [`/toolkit:php`](php.md) or [`/toolkit:go`](go.md).

## What it asks

It has no dialog of its own. A proposal that widens the task waits for your yes.

## What it changes

Nothing by itself. It is a set of rules for the code that Claude writes.

## Example

```text
Add a parcel locker as a second delivery method to the order price
```

Claude loads the skill for the new variant and searches for code that already does the job. With two fixed variants and
little logic each, the rules point to one place, such as an enum with methods, not to a class for each.

## Limits

- The project's layout wins over these rules.
- The patterns are proposals for what Claude sees in the code, not steps to apply everywhere.

## Related

- [`/toolkit:php`](php.md), [`/toolkit:go`](go.md), [`/toolkit:java`](java.md) and
  [`/toolkit:typescript`](typescript.md) load it when types are added or logic moves.
- [`/toolkit:plan`](plan.md), [`/toolkit:develop`](develop.md),
  [`toolkit:developer`](../agents/developer.md), [`toolkit:reviewer`](../agents/reviewer.md),
  [`toolkit:code-reviewer`](../agents/code-reviewer.md) and
  [`toolkit:plan-request-reviewer`](../agents/plan-request-reviewer.md) load it for new types or moved logic.
- [Which rules apply](../how-it-works/rules.md).
