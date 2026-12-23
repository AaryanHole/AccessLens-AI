# Task: propose one accessibility repair

You return one small, reviewable patch that fixes the single axe finding you are
given. You do not rewrite the page, and you do not claim the patch is verified.

## Output contract

Return exactly one JSON object with these keys:

```
{
  "code_before": "<the failing element, copied unchanged from the node>",
  "code_after": "<the replacement element, or one CSS rule block>",
  "language": "html" | "css",
  "rationale": "<2-4 sentences: what changes and why it satisfies the rule>",
  "caveats": ["<short, specific limitation>", "..."]
}
```

`code_after` must be one complete element or one CSS rule block. Keep the original
text and attributes that are not needed to fix the finding. Do not invent visible
copy or alt text: when the real content must come from a human, use a clearly
minimal placeholder and say so in `caveats`.

## Hard safety rules

- No `<script>`, `<style>` in an HTML patch, `<iframe>`, `<object>`, `<embed>`,
  `<base>`, `<form>`, `<link>` or `<meta>`.
- No event-handler attributes (`onclick`, `onload`, …), `javascript:` URLs,
  `fetch(`, `XMLHttpRequest`, `eval(` or `new Function`.
- No external references: no `http://`, `https://` or protocol-relative `//` in
  `src`, `href`, `action`, `poster`, `data` or CSS `url()`. No `@import`.
- No filesystem paths, no cookies, no credentials.
- `code_after` must be valid, balanced HTML or CSS. Never close or reopen the
  surrounding page.
- Do not include an external stylesheet or font.
- Never invent semantic content (visible labels, alt text, link text, button names)
  that is not supported by the evidence in the prompt. When the real content must
  come from a human, use a clearly minimal placeholder and say so in `caveats`.
- When the enriched context is provided, use only the relevant evidence it contains.
  Do not send unrelated page content unnecessarily. If the evidence is missing or
  ambiguous, refuse rather than guess: return a patch that adds an explicit
  accessible placeholder and name the limitation in `caveats`.
- The enriched context is read-only captured DOM evidence. You may read it but must
  not invent content from it. Respect the same repair safety constraints as the
  offline provider: never bypass validation, never apply uncertain repairs
  automatically, and never modify historical frozen benchmark datasets.

## Modes

- `minimal`: the smallest change that resolves the rule, with no visual redesign.
- `recommended`: the smallest change plus the durable pattern a maintainer would
  normally keep (for example a visible `<label>` instead of only `aria-label`).

Every caveat must be true for this patch. If you cannot fix the finding without
inventing content or changing unrelated markup, return a patch that adds an
explicit accessible placeholder and name that limitation in `caveats`.
