# GPU Lab's API

Everything the page does, a program can do. The server is at `http://127.0.0.1:8710` while the app or `gpulab serve` is
running. Send and receive JSON. An error is `{"error": "what went wrong, in words"}` with a 4xx or 5xx status.

- A request that changes something must be `Content-Type: application/json`, even with no body to send.
- Requests from another web page are refused, by their `Origin` and by the `Host` they name.
- With `--token-file`, send `Authorization: Bearer <token>`.

## State

| Request | Answer |
| --- | --- |
| `GET /api/state` | `machines` (each with `now`: its models, cards and whether it answers), `job`, `busy`, `fetching` (benchmarks on their way: how many of how many), the `tests` there are, `hub` (below), and `demo`: whether one can be opened from here (`offer`), and in one, the address of the lab to go `back` to |
| `POST /api/demo` | Opens the demo, a lab of its own beside this one with pretend machines and invented numbers, and gives its `url`. Not with a token, or on a lab open to the network |
| `GET /api/events` | The same, as server-sent events, whenever it changes |

## Machines

| Request | Does |
| --- | --- |
| `POST /api/machines` | Adds one, or changes the one whose `id` you send. `name` and `url`, and if needed `ssh`, `key` or `key_path`, `config_path`, `models_path`, `may_load`, `packs` (model name to file), `cards`. A key is never sent back, only `has_key` |
| `DELETE /api/machines/{id}` | Forgets it. Its runs stay |
| `POST /api/machines/{id}/check` | Looks at it again now |
| `POST /api/machines/{id}/packs` | Reads the model files in its folder, for Fit |
| `POST /api/machines/{id}/load`, `/unload` | `{"model": "name"}`. Only with `may_load`, and not while it's being tested |

## Results hub

A server of your own that keeps the runs of every lab on your network. `hub` in the state is its `url`, `has_key`, the `machines`
whose runs go to it, how many are `waiting`, `sent` and `refused`, and the `problem` when it isn't taking them.

| Request | Does |
| --- | --- |
| `POST /api/hub` | `{"url": "http://192.168.1.20:8700", "key": "...", "machines": ["da812e79"]}`: sets it, and tries it right away. Without a path in the address, runs go to `/api/results`. A `key` left out stays as it was, unless the address is another server's. An empty `url` switches it off |

To write a hub, take a `POST` with `Authorization: Bearer <key>` and this, and answer 200 once it's kept:

```json
{
  "format": "gpulab-results/1",
  "from": "9f2c61d0a4b87e35",
  "runs": [{"id": "12-1766900000000", "machine": "Bench box", "headlines": {}, "run": {"format": "gpulab-run/1"}}]
}
```

`run` is what a `json` export holds, and `headlines` each test's figures in a line. `from` is the lab's own, so `from` and `id`
together name a run for good. `runs` is empty when the lab only wants to know whether you answer. 400, 413, 415 and 422 mean a
run you'll never take; after anything else it's sent again a minute later.

## Fit

| Request | Answer |
| --- | --- |
| `GET /api/packs?card=16&context=32768&kv=int8` | Every known and found build, laid on a card of that many GiB. `kv` is `nvfp4`, `int8`, `fp8` or `fp16` |
| `POST /api/packs/inspect` | `{"where": "owner/name", "card": 16, "context": 32768, "kv": "int8"}`: the builds in a Hugging Face repository, by their headers |

A build's `fit.verdict` is `fits`, `spills` (runs, with that many GiB of experts in system RAM) or `no`.

## Tests

`POST /api/bench/start` tests models one after another:

```json
{
  "entries": [{"machine": "da812e79", "model": "qwen4-2.75"}],
  "tests": ["speed", "exam", "drift"],
  "options": {"size": "standard", "thinking": "off", "reps": 3, "sizes": [2048, 8192, 32768]}
}
```

`tests` are `speed`, `exam`, `drift`, `recall`, `tools` and `together`, and `benchmarks` and `custom`, below. The job's `kind`
is `standard`, `custom` or `match`. `size` is `quick`, `standard` or `long` (60, 150 or
360 questions). `thinking` is `off`, `as it comes`, `low` or `high`. `reps` is how often each timing is taken, 1 to 10.
Progress is in `job`, by `GET /api/state` or `/api/events`.

- With `benchmarks`, `options.benchmarks` is `[{"id": "gsm8k", "count": 100}]`. The questions must have been fetched.
- With `custom`, `options.custom` is a prompt, as below.

One job runs at a time, a SydeBy match included. `POST /api/bench/stop` stops it, and answers once the machines have their own models back.

## Benchmarks

| Request | Does |
| --- | --- |
| `GET /api/benchmarks` | Each one: its source, license, how many questions there are and how many are here |
| `POST /api/benchmarks/{id}/fetch` | `{"count": 100}`: brings that many here, up to 1,000 |
| `POST /api/benchmarks/look` | `{"dataset": "openai/gsm8k"}`: a Hugging Face dataset's parts, columns and first row, with a guess at which is which |
| `POST /api/benchmarks` | Adds one: `dataset`, `config`, `split`, `question`, `answer`, `choices` (columns), `how` (`letter`, `number`, `exact` or `has`), `name` |
| `DELETE /api/benchmarks/{id}` | Forgets one you added |

## Prompts, ladders and voices

A prompt is `{"task": "...", "role": "", "source": "", "shape": "", "name": "", "checks": [{"kind": "most", "value": 60}]}`.
Only `task` is needed. A custom test adds `tries` (1 to 10), `thinking`, `temperature`, `room` (tokens to answer in) and `voice`
(a kept voice's number). Checks:

| `kind` | Passes when the answer |
| --- | --- |
| `has`, `lacks` | has the text, or has no word that starts with it. Capitals don't matter |
| `any` | has one of several, with commas between |
| `exact`, `number`, `letter` | is that text, ends on that number, or picks that letter. After `ANSWER:` if it says so |
| `json` | is JSON whose objects have these keys, with commas between |
| `least`, `most`, `sentences` | has at least, or at most, that many words; or at most that many sentences |
| `calls`, `alone` | used one of these tools, or none |

| Request | Does |
| --- | --- |
| `GET`, `POST /api/custom`, `DELETE /api/custom/{id}` | The prompts you keep. Send an `id` to change one |
| `POST /api/custom/preview` | What would be sent, word for word |
| `GET`, `POST /api/ladders`, `DELETE /api/ladders/{id}` | The lab's (`built`), yours (`saved`) and the voices' own. A ladder is `{"name": "...", "rungs": [a prompt, ...]}`, up to 12 |
| `GET /api/ladders/{id}/file` | One, as a file |
| `GET`, `POST /api/voices`, `DELETE /api/voices/{id}` | Voices, in brief. Post the file itself; the same name is replaced |

A prompt whose answer can be run has `"build": "page"` (an HTML page), or `"build": "js"` with `fn` (the function's name) and
`tests`, up to 40: `{"args": [1, 2], "want": 3}`, or `{"args": [], "throws": true}`. A ladder may say how much `room` its answers
need, and which `starter` it's about, like `blender`. One from a file can't bring an MCP server.

A voice's file is `{"format": "gpulab-voice/1", "name": "...", "system": "..."}`, with, if you like, `note` (put before everything
that's said), `tools` (as the chat API takes them), `results` (what each tool says, by name) and `questions`
(`name`, `say`, `checks`). [An example](../gpulab/data/voice-example.json).

## SydeBy

`POST /api/sydeby/start` starts a match, and answers with the job; `job.match` is its number:

```json
{
  "sides": [{"machine": "da812e79", "model": "one"}, {"machine": "da812e79", "model": "two"}],
  "ladder": {"name": "Mine", "rungs": [{"task": "Say hello"}]},
  "options": {"blind": true, "thinking": "off", "temperature": 0, "room": 1500, "voice": null, "servers": ["practice"]}
}
```

`servers` are the MCP servers both sides may use, by `id`. With a voice too, the voice's own tools are still only played, and win where
two share a name. An answer's `acts` are the MCP tools it called, and `picture` says there's a picture of what it made.

| Request | Does |
| --- | --- |
| `GET /api/sydeby` | Every match, in brief |
| `GET /api/sydeby/{id}` | One, with its answers. Until a blind one is revealed: no names beside the answers, and no speeds |
| `POST /api/sydeby/{id}/vote` | `{"rung": 0, "pick": "left"}`: `left`, `right`, `tie`, `neither` or `null` |
| `POST /api/sydeby/{id}/tested` | `{"rung": 0, "place": 0, "results": [{"ok": true, "got": "3"}]}`: how a function did on its tests, for the left (0) or right (1) answer. The page runs them, since the server runs no code |
| `POST /api/sydeby/{id}/reveal` | Shows who's who, and closes the votes of a blind match |
| `GET /api/sydeby/{id}/picture/{rung}/{place}` | A PNG of what the left (0) or right (1) answer made, once both are in |
| `GET /api/sydeby/{id}/page` | It as one page that plays offline |
| `DELETE /api/sydeby/{id}` | Deletes it, and the files its models made |

`mode` is `together` (asked at the same moment) or `turns`. `shared` says they took turns because they worked in one program. An answer's `beat` is how it grew: pairs of milliseconds and
characters.

## MCP servers

| Request | Does |
| --- | --- |
| `GET /api/mcp` | The servers a match may use, `practice` first. Each has its `tools` once it's been looked at, and `on`: the ones a model gets. A key is never sent back, only `has_key`, and settings only by name. `starters` are the ones ready to add |
| `POST /api/mcp` | Adds one, or changes the one whose `id` you send. `where` is a command, an address, or another app's `mcpServers` settings as text; and if needed `name`, `key`, `env` (`NAME=value` lines) and `on`. It's looked at right away: `problem` says what went wrong. With `--token-file`, a command is refused |
| `POST /api/mcp` | `{"starter": "blender"}` adds one of the `starters`, or puts it back to how it comes |
| `POST /api/mcp/{id}/look` | Starts it, asks for its tools, and ends it |
| `DELETE /api/mcp/{id}` | Forgets it |

`{folder}` in a command becomes an empty folder for each side and prompt. For a server that works in a program that's open,
`shared` makes the sides take turns, and `before` and `after` are what the lab does around each turn: one of the server's tools and
what it's given, as `{"tool": "new_scene", "arguments": {}}` or typed as `new_scene {}`. `{folder}` works there too, and a
`picture.png` left in it is shown in the match.

## Results

| Request | Does |
| --- | --- |
| `GET /api/runs` | Every run, in brief |
| `GET /api/runs/{id}` | One run, with every answer |
| `POST /api/runs/{id}` | `{"note": "..."}` |
| `DELETE /api/runs/{id}` | Deletes it |
| `GET /api/compare?ids=3,4,5` | Up to eight runs, the rest measured from the first |
| `GET /api/answers?ids=3,4&of=exam` | One test's questions with what each run said, the ones they differ on first. `of` is `exam` or a benchmark's id |
| `GET /api/export?as=json&ids=3,4` | `json`, `csv` or `md`. Without `ids`, every run |
| `POST /api/import` | `{"runs": [...]}`, with the list from a `json` export |

## An example

What's the fastest build that isn't measurably worse than run 1?

```python
import json, urllib.request

def get(path):
    with urllib.request.urlopen("http://127.0.0.1:8710" + path) as answer:
        return json.load(answer)

ids = ",".join(str(run["id"]) for run in get("/api/runs")["runs"] if run["id"] != 1)
seen = get(f"/api/compare?ids=1,{ids}")
good = [(against.get("faster") or 0, run["model"]) for run, against in zip(seen["runs"][1:], seen["against"])
        if against["exam"] and against["exam"]["verdict"] != "worse"]
print(max(good, default="none"))
```
