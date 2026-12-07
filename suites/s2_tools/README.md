# S2 Tools

S2 evaluates reliable function calling against a deterministic in-memory world. Each seed creates users, orders, products, weather, and a date context. The default 150 tasks are distributed as single 30, parallel 25, multi-step 30, argument reasoning 25, distractors 20, and no-tool 20.

## Examples

- `single`: “Find the user named Varenholt...” requires one exact `find_user` call.
- `parallel`: independent lookups can be emitted in one assistant turn.
- `multi_step`: find a user, list orders, then refund the unique latest order; the state diff is checked.
- `arg_reasoning`: date, unit, and enum arguments are canonicalized before comparison.
- `distractors`: the offered catalog contains near matches, but only one tool is valid.
- `no_tool`: an out-of-domain request must receive a non-empty answer without any call.

Tool schemas are closed (`additionalProperties: false`) and outputs are sorted JSON. Unknown tools, malformed JSON, schema errors, forbidden mutations, and unnecessary reads are tracked separately. Partial credit is `matched / (required + forbidden + unnecessary)`, capped below one; a zero denominator scores zero unless the final no-tool answer is correct.

The oracle tests build a conversation from each task's golden calls and achieve 100% over all 150 tasks. The random-agent test samples offered tools and arguments and must remain below 10%. Handwritten trace fixtures live under `tests/golden/`; expected arguments are test data only and never enter suite prompts.

## Options and Determinism

Use `n_tasks: 150` for the recommended run. `categories` may override the category mix, `max_turns` defaults to 10, and `distractor_range` controls distractor breadth. Unknown options fail before model work. Every world and order uses a task-local seeded RNG. Tool names and entities are invented rather than copied from public function-calling benchmarks.

The suite is mode- and model-agnostic. A new run id is required after changing catalog templates or task generation. The assigned mock backend port for local integration tests is 8092.
