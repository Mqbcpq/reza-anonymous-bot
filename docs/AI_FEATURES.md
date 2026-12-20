# AI feature module

The first AI expansion introduces deterministic task routing and coarse local intent signals.

## Supported tasks
- Reply suggestion
- Rewrite, shorten, expand, and correct
- Translate (target language supplied by caller)
- Summarize
- Classify coarse intent/tone

## Safety and privacy
- Input is capped at 5,000 characters before prompt construction.
- Embedded text is treated as untrusted input.
- The module does not store content or call external providers.
- Classification is advisory only and must never independently block or punish a user.
- Do not infer identity or sensitive personal traits.
- High-risk or urgent-help signals are routed for careful handling, not automatic action.

## Integration
Call `build_task_prompt(task, text, target_language)`, then pass the returned prompt to the configured provider only when the user has been clearly informed and the applicable AI feature is enabled. Keep provider credentials in environment secrets. Use explicit user confirmation before sending generated replies.
