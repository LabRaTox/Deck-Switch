/**
 * Wie oft ein Plugin geladen wurde, alle Fassungen zusammen.
 *
 * Der Katalog nennt nur die neueste Fassung, und deren Zahl beginnt mit jeder
 * Veröffentlichung bei null. `null` heißt: Die Fassungen sind noch nicht
 * bekannt. Dann steht besser keine Zahl da als eine zu kleine.
 */
export function downloadsGesamt(
  fassungen: { downloads: number }[] | null | undefined,
): number | null {
  if (!fassungen?.length) return null;
  return fassungen.reduce((summe, fassung) => summe + fassung.downloads, 0);
}
