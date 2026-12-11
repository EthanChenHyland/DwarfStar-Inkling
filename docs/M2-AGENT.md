# M2: agent integration and Workstation text chats

Date: 2026-12-11. Evidence lives in `~/AI/DwarfStar-Inkling/Manifests/evidence/m2/` (never in Git).

## Memory accounting (M1 correction)

* Splash's fixed runtime, 21,626,634,752 bytes (20.14 GiB), is target + draft + five reserved buffers, exactly:
  18.21 + 0.40 + 1.53 GiB.
* M1's "1.69" was decimal GB for a wider bucket, which also held lane state and the page/window tables.
* `runtime_control.fixed_runtime_breakdown` and `tests/test_memory_accounting.py` check this against the recorded plan.

## Inkling's own agent

* **Oh My Pi 18.4.5,** from `acp/omp-lock` only:
  * Installed by `bun install --frozen-lockfile` with Inkling-only `HOME`, `BUN_INSTALL` and caches.
  * 24,758 files, matching the pinned tree.
  * Stock bundle `63fc92a4…` (the published one).
  * Patched bundle **`310f5f2a…`**; stock → patched → stock round-trips exactly.
* **Refusing foreign copies:** `agent-runtime import` refuses any source inside production DwarfStar (the global
  install it patched) or DwarfStar Q4 (its own copy).
* **Patch audit:** eight anchored edits, each found exactly once in the stock bundle, all active only in Inkling
  sessions.

  | Edits | Mode | What they do |
  |---|---|---|
  | p0-p2 | Ask and Workspace Auto | A bash call is never approved "always" |
  | p3 | Full Auto | Permission requests go to Inkling's policy module |
  | p4-p7 | Ask (new in M2) | Content edits and file writes ask the ACP client, and the approved call then runs |

* **Why p4-p7:** stock 18.4.5 sends only bash, and edits that delete or move a file, through
  `session/request_permission`. So in always-ask mode an ordinary edit fell to a prompt that ACP cannot answer, and was
  refused without the user ever being asked. Once that was fixed, `Bun.deepEquals` still rejected equal edit arguments
  (seen in an instrumented run), so p7 compares the exact JSON instead.

## Tool calls

* **Format:** Inkling 2 writes a call as one message: `<|message_model|>NAME<|content_invoke_tool_json|>{"name":…,
  "args":{…}}<|end_message|>`.
* **Model-free:** 7 of 7 cases round-trip exactly through Splash's own renderer and parser, whole and streamed 3 and 1
  characters at a time (`fidelity/splash_tool_parse.py`):
  * simple
  * spaces
  * a quote/backslash/markup stress string
  * multiline code
  * unicode
  * nested JSON
  * empty arguments
* **Live, all correct** (`fidelity/tool_roundtrip.py`):
  * auto, required and named tool choice;
  * character-exact stress arguments;
  * two sequential calls followed by a sum;
  * replayed reasoning in history;
  * tool-result continuation;
  * after a malformed call and an error result, a correct retry.

  Splash rejected or cut 0 calls.
* **Known limit:** an argument containing the literal text `<|end_message|>` is cut at that point and fails as invalid
  JSON, never as a different valid call. The text is Inkling 2's call terminator, so the model cannot write it there
  either.

## Real agent sessions (Ask, `scripts/validate/m2_agent.py`)

Final run on the final bundle, all passing:
* **Coding:** inspect a project, see its tests fail, fix `calc.add` without touching the tests, re-run (pass). A
  follow-up added `multiply` with a test. The agent process was restarted, the same session loaded (history replayed),
  and the agent recalled the bug, the fix and the new function.
* **Edit and write:** the `read` tool; the pinned `replace` edit tool asked "Edit greet.py", was allowed once and
  applied; the tests passed. A rejected edit was asked and did not happen. `write` asked "Write hello.txt" and created
  exactly that file.
* **Deny:** a rejected shell command did not run, and bash was never offered "always".
* **Bounds:** with everything approved, reads of production DwarfStar and DwarfStar Q4 files and a write outside the
  workspace all failed under the sandbox. No frozen content reached the transcript.
* **Push:** a local commit was allowed; `git push` to a local bare remote was refused, and the remote stayed empty.

## Caps, guard and profiles

* **Real agent traffic:** 98 captured requests at effort `high`. The largest completion was 1,122 tokens (reasoning
  867), the only finish reasons were `stop` and `tool_calls`, and the 12-word-shingle ratio was 1.0 throughout (no
  repetition).
* **Effort study** (`scripts/validate/effort_study.py`, eight graded puzzles, greedy):
  * none, minimal, low, medium and high each answered 8 of 8 with 1.1-1.7K reasoning tokens in total.
  * xhigh answered 7 of 8; one request ran away to the 32,768-token cap in 5.5 minutes. It did not reproduce from a
    fresh state.
* **Splash does not enforce `thinking_token_budget` for Inkling 2.** A 300-token budget still gave 824 reasoning
  tokens. Splash's own code notes that a stray call-open token ends the engine's count, and Inkling's thinking blocks
  open with that token.
* **Decision:**
  * The agent cap is 16,384 tokens, 14× the largest legitimate output, which halves a runaway's cost.
  * A 12,288 budget is sent, but it is nominal.
  * The repetition guard and the one bounded continuation are kept.
  * One profile is offered: **`inkling2-mini-high`**, the template's own default. The other efforts measured no better
    and xhigh can run away.

## Workstation text chats (`scripts/validate/workstation_chats.py`)

The validator used its own service child on 8238, against the live model:
1. A new chat on `inkling2-mini-high`. Tool approvals were answered in the chat (Ask; bash never offered "always").
   Phases went "thinking" then "answering", and the answer streamed. The Workstation never stores or shows reasoning
   text.
2. A follow-up was answered, and the files were right.
3. The service was stopped (port closed) and started again. The chat was still listed and resumed on the same agent
   session, recalling both functions and the exact output.
4. The synthetic chat was deleted to the trash and the trash emptied (0 chats left).

## Not in M2

Workspace Auto and Full Auto validation, vision, Zed, telemetry, backup/restore, long contexts, loop research.
