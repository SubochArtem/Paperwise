export function formatDate(iso: string | null | undefined, language: string): string {
  if (!iso) return '—'
  return new Date(`${iso}T00:00:00`).toLocaleDateString(language)
}
