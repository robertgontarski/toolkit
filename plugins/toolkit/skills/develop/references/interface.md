# Something users see

Pages, components, styles, templates, e-mails and the texts in them, in any language.

1. **Where the look comes from.** If the task, the ticket or the plan names a design, read it before the first line with
   the tool this session has, and take sizes, colours, states and texts from it. If you cannot open it, or the link
   names no single frame, ask `Design`: a picture or the values (Recommended), follow the closest page of the project,
   talk it through. Do not paste the code a design tool generates.
2. **What it is made of.** Use the project's components, tokens and icons first, and read their props from the code. No
   fixed colour or size where a token exists.
3. **Every state**: hover, focus, disabled, loading, empty, error. What the design leaves open is an assumption.
4. **Everybody can use it.** A button is a `<button>`, a link an `<a>`. Everything works with the keyboard alone, and
   the focus stays visible. A dialog takes the focus and gives it back. Every field has a label, because a placeholder
   is none, and an error is connected to its field. Icon buttons have a name. Text has a contrast of 4.5:1. It works at
   a width of 320 pixels, and new motion respects `prefers-reduced-motion`.
5. **Texts.** If the project has a catalog, every new text gets a key in all its languages, one message per sentence
   with placeholders. Plurals, numbers, money and dates go through its library, never `count === 1`.
6. **See it run** on the route a user takes, in a build of this working tree. Use the new part once with the keyboard,
   walk through one real flow and look at the console. Ask before a click that pays, sends, deletes or uploads
   something. Without a browser write under `Seen` that nobody has opened the page.
