/**
 * Die Bilder eines Plugins in der Sprache der Oberfläche.
 *
 * Die meisten Plugins haben nur einen Satz für alle Sprachen. Er gilt überall,
 * wo es keinen eigenen gibt. Das Backend entscheidet beim Ausliefern genauso.
 */
export function imagesFor(
  language: string,
  general: string[] | undefined,
  byLanguage: Record<string, string[]> | undefined,
): string[] {
  const own = byLanguage?.[language];
  return own?.length ? own : (general ?? []);
}
