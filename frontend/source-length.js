export const SOURCE_CHARACTER_LIMIT = 20_000;

// Strings and CodeMirror documents expose a length in UTF-16 code units.
// Only texts between these bounds need to be scanned for surrogate pairs.
export function exceedsCharacterLimit(text, limit = SOURCE_CHARACTER_LIMIT) {
  if (text.length <= limit) return false;
  if (text.length > 2 * limit) return true;
  return Array.from(text.toString()).length > limit;
}
