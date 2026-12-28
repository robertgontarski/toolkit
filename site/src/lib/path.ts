/** The address of a page of this site: `path('start/install/')`. Content in Markdown writes `/toolkit/...` itself. */
export function path(page: string): string {
  return `${import.meta.env.BASE_URL.replace(/\/$/, '')}/${page}`;
}
