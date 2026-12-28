/** What stands in a `<code>`, with each option such as `--hard` kept on one line. */
export const unbroken = (content: string) =>
  // The lines of a code block come with markup of their own and stay as they are.
  content.includes('<') ? content : content.replaceAll(/(?<![\w-])--?[a-z][\w-]*/g, '<span class="unbroken">$&</span>');
