# AI feature module

The first AI expansion introduces deterministic task routing and coarse local intent signals.

## Supported tasks
- Reply suggestion
- Rewrite, shorten, expand, and correct
- Translate (target language supplied by caller)
- Summarize and classify coarse intent/tone
- Transcribe short voice/audio messages (notice acknowledgement required, Gemini, 10 MB limit)
- Classify coarse intent/tone

## Safety and privacy
- Input is capped at 5,000 characters before prompt construction.
- Embedded text is treated as untrusted input.
- The module does not store content or call external providers.
- Classification is advisory only and must never independently block or punish a user.
- Do not infer identity or sensitive personal traits.
- High-risk or urgent-help signals are routed for careful handling, not automatic action.

## Telegram commands and notice
The bot owner controls the global AI runtime with `/ai_on` and `/ai_off`. Senders see an external-processing notice in `/start` and acknowledge it once with an inline button. There are no user-facing AI enable/disable commands. Both global enablement and the stored acknowledgement are checked before text, image, and audio AI processing. A sender can contact the owner to request that processing stop or to request deletion.

After opting in, send:
- `/rewrite text` to rewrite
- `/shorten text` to shorten
- `/expand text` to expand
- `/correct text` to correct spelling and grammar
- `/translate German | text` to translate into the requested language
- `/summarize text` to summarize

## Integration
Call `build_task_prompt(task, text, target_language)`, then pass the returned prompt to the configured provider only when the user has been clearly informed and the applicable AI feature is enabled. Keep provider credentials in environment secrets. Use explicit user confirmation before sending generated replies.
