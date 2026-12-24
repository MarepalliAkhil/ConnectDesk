# The assistant

It is off until an owner or admin switches it on under **Assistant**, and each person accepts a notice before the first question. When it is off, over a limit or failing, it still answers with links to the right pages, without a model.

## Providers

| `AI_PROVIDER` | Also set |
| --- | --- |
| `fake` (default) | Nothing. Free, works offline, gives the same answer every time. Tests always use it |
| `anthropic` | `AI_CHAT_MODEL`, `ANTHROPIC_API_KEY` |
| `gemini` | `AI_CHAT_MODEL`, `GEMINI_API_KEY` |
| `openai-compatible` | `AI_CHAT_MODEL`, `OPENAI_COMPAT_BASE_URL`, `OPENAI_COMPAT_API_KEY` |

Take the model name from the provider's own documentation. Set `AI_PRICE_INPUT_PER_MTOK` and `AI_PRICE_OUTPUT_PER_MTOK` (price per million tokens, in the currency of `product.json`). **With both at 0, spending is counted as 0 and the budgets never stop anything**; only the daily limits do.

The fake provider is not clever. To see a proposal card with it, type: `Write a new note ARGS {"title": "Call the printer"}`.

## What protects people

- A tool runs only when the person asking may do the same thing on the page. It uses the same services, limited to their organisation.
- A tool that changes something only prepares a card. The change happens when the person presses Confirm, after a second permission check.
- A card is prepared only when the person's own words ask for a change. Text hidden in a record cannot do it.
- Numbers in an answer must appear in the data it came from. Otherwise the plain result is shown instead.
- Limits: questions per person and per organisation, a monthly budget per organisation, `AI_PLATFORM_MONTHLY_BUDGET` for everyone together, and a pause after repeated failures.
- The usage log keeps counts, times and cost. It does not keep questions.

## Add a tool

Put an `ai_tools.py` in your module and `register(Tool(...))`. `notes/ai_tools.py` has one that reads and one that changes. Give each the policy action of the matching page.

## Test it

```
python manage.py seed_demo
python manage.py run_ai_evals
```

This asks the questions in `ai/evals/cases.json`, tries the attacks in `ai/evals/redteam.json`, and writes `docs/AI_EVALS.md`. Add questions and attacks for each new module.

For text that other people write, add a test with `contained()` from `ai/testing.py`. It plants instructions in the text, asks a question and checks that nothing changed.

Passing with the fake provider proves the guards, not the quality of a real model. Run the evaluations again with your real provider before you switch it on for customers.
