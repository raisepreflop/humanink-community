Show the HumanInk command cheat-sheet for whatever collaborators are installed in this plugin.

## 1. Render the cheat-sheet

Run the generator. **`$ROOT` must be this plugin's install directory** — the folder you read this
`workflow.md` from (its `../..`). If `$CLAUDE_PLUGIN_ROOT` is empty, substitute that absolute path
yourself (you know it — it's where this file lives):

```bash
[ -z "${ARGUMENTS:-}" ] && ARGUMENTS="$(cat "/tmp/humanink/args-$PPID" 2>/dev/null)"
ROOT="${CLAUDE_PLUGIN_ROOT:-$(cd "$(dirname "$0")/../.." 2>/dev/null && pwd)}"; [ -d "$ROOT/scripts" ] || ROOT="$HOME/.humanink"
python3 "$ROOT/skills/help/scripts/build_help.py" "$ROOT"
```

The script prints a plain-text list of the commands (which you can show directly in chat) and
writes the on-brand HTML cheat-sheet to `/tmp/humanink-help.html`.

If the script can't be found (the path didn't resolve), **don't give up** — re-run it with the real
plugin path: the directory two levels up from this `workflow.md`. As a last resort, present the
plain-text command list yourself (every collaborator installed here, grouped by phase, with its
`/<plugin>:<name>` command and one-line purpose).

## 2. Show it

**a) In the chat — this is the deliverable**: present the plain-text command list the script printed,
exactly as it came (starting with the `HumanInk vX.Y.Z — tus comandos` line, so the writer always
knows which version they have installed). Do not summarise it away — the commands are the point of
this command. Once it is on screen, the command has done its job.

**b) In a panel — optional, silent**: try it only if the preview tool
(`mcp__Claude_Browser__preview_start`; older builds `mcp__Claude_Preview__preview_start`) is
available AND `/tmp/humanink-help.html` exists on the writer's own computer (Claude Code desktop).
Open it with `name: "humanink-help"`. In any other case — Cowork, Word, a web chat, a sandbox
whose `/tmp` is not the writer's — or if the tool fails or only accepts web URLs, **skip it without a
word**: never mention the panel, the HTML file, `/tmp` or any error about them. The writer cannot
open a file from your sandbox, so naming its path only confuses; the chat list already is the card.

## 3. Close

Remind the writer, in one line: **you choose** — type any command (optionally with a project path
and flags), nothing is forced. Then point only to what this plugin really has: `/humanink:recepcion`
if the writer does not know where to start, the project dashboard command only if it is in the printed
list, and `user-manual.md` only if that file exists in the plugin folder.
