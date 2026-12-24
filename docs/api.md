# GPU Lab's API

Everything the page does, a program can do. The server is at `http://127.0.0.1:8710` while the app or `gpulab serve` is
running. Send and receive JSON. An error is `{"error": "what went wrong, in words"}` with a 4xx or 5xx status.

- A request that changes something must be `Content-Type: application/json`, even with no body to send.
- Requests from another web page are refused, by their `Origin` and by the `Host` they name.
- With `--token-file`, send `Authorization: Bearer <token>`.

## State

| Request | Answer |
| --- | --- |
| `GET /api/state` | `machines` (each with `now`: its models, cards and whether it answers), `job`, `busy`, and the `tests` there are |
| `GET /api/events` | The same, as server-sent events, whenever it changes |

## Machines

| Request | Does |
| --- | --- |
| `POST /api/machines` | Adds one, or changes the one whose `id` you send. `name` and `url`, and if needed `ssh`, `key` or `key_path`, `config_path`, `models_path`, `may_load`, `packs` (model name to file), `cards`. A key is never sent back, only `has_key` |
| `DELETE /api/machines/{id}` | Forgets it. Its runs stay |
| `POST /api/machines/{id}/check` | Looks at it again now |
| `POST /api/machines/{id}/packs` | Reads the model files in its folder, for Fit |
| `POST /api/machines/{id}/load`, `/unload` | `{"model": "name"}`. Only with `may_load`, and not while it's being tested |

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

`tests` are `speed`, `exam`, `drift`, `recall`, `tools` and `together`. `size` is `quick`, `standard` or `long` (60, 150 or
360 questions). `thinking` is `off`, `as it comes`, `low` or `high`. `reps` is how often each timing is taken, 1 to 10.
Progress is in `job`, by `GET /api/state` or `/api/events`.

`POST /api/bench/stop` stops, and answers once the machines have their own models back.

## Results

| Request | Does |
| --- | --- |
| `GET /api/runs` | Every run, in brief |
| `GET /api/runs/{id}` | One run, with every answer |
| `POST /api/runs/{id}` | `{"note": "..."}` |
| `DELETE /api/runs/{id}` | Deletes it |
| `GET /api/compare?ids=3,4,5` | Up to eight runs, the rest measured from the first |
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
