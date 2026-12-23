/**
 * BCP 47 helpers for the language repair.
 *
 * The list is only a shortcut: any valid tag can be typed. The checks mirror the
 * server so the user sees the problem before a request is sent, and the server
 * still validates everything it stores.
 */

export interface LanguageChoice {
  tag: string;
  label: string;
}

/** Select value that switches to the free-text tag field. */
export const LANGUAGE_TAG_CUSTOM = "__custom";

export const COMMON_LANGUAGES: LanguageChoice[] = [
  { tag: "en", label: "English" },
  { tag: "en-US", label: "English (United States)" },
  { tag: "en-GB", label: "English (United Kingdom)" },
  { tag: "es", label: "Spanish" },
  { tag: "es-419", label: "Spanish (Latin America)" },
  { tag: "fr", label: "French" },
  { tag: "de", label: "German" },
  { tag: "hi", label: "Hindi" },
  { tag: "ar", label: "Arabic" },
  { tag: "pt-BR", label: "Portuguese (Brazil)" },
  { tag: "zh-Hans", label: "Chinese (Simplified)" },
  { tag: "zh-Hant", label: "Chinese (Traditional)" },
  { tag: "ja", label: "Japanese" },
  { tag: "ru", label: "Russian" },
];

const TAG =
  /^(?:[A-Za-z]{2,3}(?:-[A-Za-z]{3}){0,3})(?:-[A-Za-z]{4})?(?:-(?:[A-Za-z]{2}|[0-9]{3}))?(?:-(?:[A-Za-z0-9]{5,8}|[0-9][A-Za-z0-9]{3}))*(?:-[0-9A-WY-Za-wy-z](?:-[A-Za-z0-9]{2,8})+)*(?:-x(?:-[A-Za-z0-9]{1,8})+)?$/;

/** The user-facing problem with a tag, or null when it can be sent. */
export function languageTagProblem(value: string): string | null {
  const text = value.trim();
  if (!text) {
    return "Choose the page's primary language. AccessLens never guesses it.";
  }
  if (text.length > 35) {
    return "A language tag has at most 35 characters.";
  }
  if (
    !/^[A-Za-z0-9-]+$/.test(text) ||
    text.includes("--") ||
    text.startsWith("-") ||
    text.endsWith("-")
  ) {
    return "Use letters, digits and single hyphens, for example en-GB or pt-BR.";
  }
  if (!TAG.test(text)) {
    return `"${text}" is not a valid BCP 47 tag. Use en, en-GB, pt-BR or zh-Hant-TW.`;
  }
  if (/^(?:und|zxx)(?:-|$)/i.test(text)) {
    return `"${text}" does not name a language.`;
  }
  return null;
}

/** Trim the tag so the request carries exactly what the user confirmed. */
export function cleanLanguageTag(value: string): string {
  return value.trim();
}
