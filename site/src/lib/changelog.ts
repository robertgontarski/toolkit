import type { MarkdownHeading } from 'astro';

/** The changelog without its title, its introduction and an Unreleased section that has no entry. */
export function withoutEmptyUnreleased(text: string): string {
  // The section ends at the next one, or at the links of the versions at the bottom. An entry is what release.py counts.
  const unreleased = /^## \[Unreleased\][ \t]*\n(.*?)(?=^## |^\[[^\]]+\]: |(?![\s\S]))/ms;
  return text
    .slice(text.search(/^## /m))
    .replace(unreleased, (section, notes: string) => (/^(?!#).*\S/m.test(notes) ? section : ''));
}

function versionAnchor(heading: string): string {
  if (heading === 'Unreleased') return 'unreleased';
  const [, version, date = ''] = /^(\d+\.\d+\.\d+) - (\d{4}-\d{2}-\d{2})$/.exec(heading) ?? [];
  const day = new Date(`${date}T00:00:00Z`);
  // The second look refuses a day such as 30 February, which Date moves into March.
  if (!version || Number.isNaN(day.getTime()) || !day.toISOString().startsWith(date))
    throw new Error(`CHANGELOG.md: the heading "${heading}" is not a version X.Y.Z with its date YYYY-MM-DD`);
  return version;
}

/**
 * The rendered changelog with the number of a version as its address. The anchors of the renderer are made of the words,
 * so a date would be part of them, and every release would move those of the kinds, such as `added-3`.
 */
export function withVersionAnchors(rendered: { html: string; metadata?: { headings?: MarkdownHeading[] } }) {
  const anchors = new Map<string, string>();
  const kinds = new Map<string, number>();
  let version = '';
  const headings = (rendered.metadata?.headings ?? []).map((heading) => {
    let slug: string;
    if (heading.depth === 2) slug = version = versionAnchor(heading.text);
    else {
      const kind = `${version}-${heading.text.toLowerCase().replaceAll(/[^\p{L}\p{N} -]/gu, '').replaceAll(' ', '-')}`;
      const before = kinds.get(kind) ?? 0;
      kinds.set(kind, before + 1);
      slug = before ? `${kind}-${before}` : kind;
    }
    anchors.set(heading.slug, slug);
    return { ...heading, slug };
  });
  // The id of a heading and the address of the link icon behind it
  const html = rendered.html.replaceAll(
    /(<h[1-6] id="|<a class="sl-anchor-link" href="#)([^"]*)/g,
    (_, before: string, slug: string) => before + (anchors.get(slug) ?? slug),
  );
  return { ...rendered, html, metadata: { ...rendered.metadata, headings } };
}
