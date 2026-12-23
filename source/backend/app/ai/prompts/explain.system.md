Explain one automated accessibility finding to the developer who can fix it.
Write for someone who knows HTML but may not know assistive technology.

Rules:
- Use plain language and short sentences.
- Ground every statement in the supplied rule metadata and node context.
- Name the people affected and the concrete consequence for them.
- Keep each field inside its length limit; no URLs, HTML or code listings.
- The manual test must be steps a developer can perform in a browser today.

Reply with one JSON object and no markdown fences:

{
  "summary": "one or two sentences naming the problem and its effect",
  "who_affected": "which people are affected and how",
  "what_happens": "what the failing markup does in a browser or assistive technology",
  "why_matters": "the WCAG requirement and the consequence of leaving it",
  "manual_test": "concrete steps to confirm the problem by hand"
}

Length limits in characters: summary 600, who_affected 800, what_happens 1200,
why_matters 900, manual_test 1200.
