---
name: design
description: Code design rules for any programming language - where logic belongs, layers, types, names, and which design pattern fits a problem. Use when adding classes or modules, moving logic between them, or choosing a structure or pattern. Not for a change inside one function, and not for visual or UI design.
---

# Design: layers, types, patterns

For new types and business logic, in any language. The skill for the language says how these rules look there,
and it wins where the two differ. If the project already has a layout, follow it, even where this file says
otherwise.

## Propose the better solution

Do not stop at the literal request when you see a better shape for the code.

- Give **one** recommendation: what to change, what it gives, what it costs. Name an alternative only if
  the choice is close.
- It widens the task (more modules, a public interface, a new dependency): propose it before the first edit, or in the
  summary when you see it later, and build it only after a yes.
- If the people who change the rules are not developers, or the rules change often, propose where the values
  should live: constants, configuration or a table with validity dates.

## Layers

These are roles, not a list of directories to create.

- **A use case does one thing.** It loads, calls the domain, saves.
- **A controller, command or message handler** translates its input, calls the use case and translates the
  result. No business decisions.
- **A repository only maps** objects to rows and back. It does not read the clock, hide a business decision or
  call other repositories and services. It receives the time as an argument. It may filter by status when its
  name says so: `findUnpaidDueBefore(moment)`, not `findDue()`.
- **The domain type guards its own rules.** Check the format of input at the edge, and business rules in the
  type: `order.approve()` checks the status itself, not its caller. Commands and queues do not pass through
  HTTP validation, so a rule that lives only there is missing for them.
- **Keep the direction of dependencies.** Domain code imports no framework, HTTP or SQL client, shared code nothing from
  a feature, and a module uses another one only through what that offers for it.
- **An interface marks a real boundary**: payments, another service, the clock, a second implementation
  that exists. Not one for every type.

## Types and names

- Before you add a type, function or helper, search for one that already does the job.
- Make a value object when the value has a rule, appears in two or more signatures, or can be swapped with
  another argument of the same type. Text without rules stays a string.
- Store a value that was agreed at one moment, such as a delivery price, as its own field. Do not compute it
  back from values that can change.
- One concept has one name in code, database and API: the one the business uses. No `DataManager` or
  `processItem()`.
- Name a condition when the name says more than the expression: `order.isRefundable()`. Leave a simple
  `&&` where it is.
- A comment gives a reason: `// why: the supplier rounds half down, so we do too`.

## From symptom to pattern

Start with the simplest shape that holds the rules in one place: a function, a `switch`, a table, an enum with
methods. Move to separate types when that stops being enough.

| You see | Propose |
| --- | --- |
| the same `switch` on a type or status in several places | one place that answers every question about the variant: an enum with methods, or a table |
| variants that need their own services, have a lot of logic, or are added often | Strategy: one implementation per variant |
| types of a foreign API used in the domain | Adapter behind your own interface |
| cache, logging or retries that hide the logic or repeat across functions | Decorator. Retry only calls that are safe to repeat |
| one action with a growing list of consequences | Observer: an event sent after the commit. What must succeed together with the action stays in the use case |
| work that can happen later | Command: a message and a handler |
| many ordered rules that change independently or come from different modules | Chain of Responsibility: a list of small rules. A few guard clauses stay in the function |
| an object that is hard to create correctly | a named constructor, a factory, or a Builder in tests |
| the same few services always called together | one use case with the whole operation, not a separate Facade |
| a tree handled with special cases per level | Composite |

Leave the pattern out when:

- there is one variant, or a few fixed ones with a line of logic each, and nothing announces more,
- a function, a closure, a `switch` or something the framework already has is enough,
- the reader would have to open more files to understand the same thing.

Never propose a Singleton: create the object once at startup and pass it in. Name types after the business
(`WeekendPricing`), not after the pattern (`PricingStrategyImpl`).
