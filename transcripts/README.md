# Transcripts (AI usage)

| File | What it is |
|---|---|
| `claude_code_session.md` | The full working conversation between the student and Claude (Claude Code, Claude Opus 5.5), exported from Claude Code's session file. The student's messages and Claude's replies are in order. Each tool call is reduced to a one-line summary (e.g. "🔧 *Bash*: Run collector unit tests"). Tool outputs and the model's internal reasoning are left out. The student's answers to Claude's multiple-choice questions are kept. |
| `PROJECT_LOG.md` | The project log Claude kept during the work, updated after every request: what was done, every decision with its reason and the alternatives, key numbers and caveats. |

Notes:
- Timestamps, dates and the student's email address were removed. The conversation text itself is unedited.
- When the conversation grew too long, Claude Code summarized the earlier part. These points are marked in the transcript.
- The first design and data-collection sessions ran in a different tool and are not included.
- The LLM judge's prompts and verdicts are not conversations. They are in `experiment/judge.py` and `outputs/judge/`.
