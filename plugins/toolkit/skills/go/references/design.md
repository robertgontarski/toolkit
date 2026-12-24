# Design in Go

Load the `toolkit:design` skill first: it says where logic belongs and which pattern fits. This file shows how that
looks in Go, and what not to carry over from Java, C# or PHP.

## Packages and interfaces

- Start with one package, or `cmd/` and `internal/<feature>`, and split when a real boundary appears. Do not create
  `domain`, `application` and `infrastructure` directories by default: they force exported fields and mapping
  for every feature. Add `pkg/` only if the project already has it.
- Declare an interface in the package that uses it, with only the methods it calls, and only when there is a
  second implementation, a test double that is needed or an import cycle to break. Return the concrete type.
  The exception is an interface that is itself the contract, such as `io.Reader` or `slog.Handler`.
- Wire dependencies in `main`. No `init()` or changeable globals for wiring, configuration or I/O.
- Settings go in a config struct. Functional options fit a public API where most callers pass none. If zero is
  a legal setting, it cannot also mean "default": use a pointer or a name such as `DisableRetries`.

## Types

- `NewX` and unexported fields do not stop `pkg.X{}`. Make the zero value valid, or recognisable and rejected.
- Let the zero value of an enum mean "unknown", unless it is a safe default. An unmarshaler does not run for a
  missing field, so check required enums after decoding.
- `encoding/json` ignores unexported fields without an error. A value object needs its own marshalling methods or a
  separate type at the edge.
- `MarshalJSON`, `MarshalText`, `String` and `LogValue` get value receivers. On a pointer receiver they are
  skipped when a value is passed.
- Copy slices and maps when you store or hand them out. `slices.Clone` and `maps.Clone` are shallow. An
  immutable-looking builder with value receivers must copy its slices in every step, or two queries made from
  one base overwrite each other.
- Do not embed a type that has `MarshalJSON` or `String`, `time.Time` included, next to other fields: its method
  takes over the whole struct. Do not embed a mutex in an exported type, `Lock` becomes part of the API.

## Errors

- Return the `error` type and a literal `nil`. A nil `*MyError` assigned to an `error` is not nil, and
  `go vet` says nothing. The same happens to a nil pointer passed as an optional interface dependency.
- Use one form per error type, pointer or value: `errors.As` with the other one is silently false, or panics if
  `Error` has a pointer receiver.
- `errors.Is` on a joined error is true if **any** part matches. Before you treat a result as a clean
  cancellation, make sure nothing else is in it.
- When a new condition blocks an existing operation, wrap the existing sentinel with the real reason. Old callers
  still match it.

## Patterns

| Pattern | In Go |
| --- | --- |
| Strategy, Command | a func type; a map for lookup by key, checking `ok`; a `switch` for a small closed set. An interface when a variant has several methods or state |
| Decorator | a type that holds the interface, or a function `func(http.Handler) http.Handler` |
| Observer | an outbox row for events that must not be lost. In process: copy the subscribers under the lock, call them after unlocking |
| Chain of Responsibility | a slice of functions; in middleware `return` right after writing a response |
| State | a typed status and a transition table. For stored state `UPDATE ... WHERE id = ? AND status = ?` and a check of the affected rows |
| Template method | a function parameter. Embedding does not work: the embedded type never calls the outer method |

- When you move a call to a dependency out of a lock, existing implementations may rely on being called one at a
  time. Keep that, or document that they must be safe for concurrent use.
- Release a reservation or an "in progress" mark with `defer`, so that a panic in foreign code does not leave it.

## Decorators that lose something

- A decorator hides the optional interfaces of what it wraps. An `http.ResponseWriter` wrapper needs
  `Unwrap() http.ResponseWriter`, see `http.md`.
- Embed an interface to decorate, never a concrete type: its other methods, such as `ReadFrom`, bypass yours.
- A `slog.Handler` that embeds another one must also override `WithAttrs` and `WithGroup` and wrap their result.
  Otherwise `logger.With(...)` silently loses the decorator.
- Neither `LogValue` nor `ReplaceAttr` reaches fields inside a struct, slice or map logged as one attribute, so
  secrets leak. Log chosen fields, or put `LogValue` on the outer type.
- An `http.RoundTripper` clones the request before it changes headers, and returns a nil error for every response it
  got, whatever the status.
