# GPU Lab

A desktop app that tests language models on the graphics cards someone owns, above all builds of one model cut to
different card sizes (STQ `.basalt` files). Python 3.11+, aiohttp, SQLite, plain JavaScript with no build step.

- **This repository is public.** Never commit a real machine's name, address, user or key, or a run from one. Examples use
  made-up names; `gpulab demo` and the tests use `sim.py`, whose runs are always marked simulated.
- `packs.py` reads files' headers. `fit.py` lays a build on a card; its figures and their sources are in
  `data/catalog.json`: add a source with every figure.
- `engine.py` is one model server's API. `machines.py` is a machine: SSH tunnel, cards, loading. `trials/` is the tests,
  one module each with `NAME`, `WHAT`, `plan` and `run`. `runner.py` runs them; `compare.py` judges them; `store.py` keeps
  them. `benchmarks.py` fetches published tests; `checks.py` marks an answer (data only: never a pattern, never code);
  `custom.py` is a prompt somebody writes; `voices.py` is an assistant to be played, whose tools are never run; `sydeby.py`
  is a match between two models. `server.py` is the API (`docs/api.md`, keep it in step), `cli.py` the commands, `window.py` the app's window.
- The lab never loads or unloads a model on a machine without `may_load`, and always puts back what was loaded.
- Until a blind match is revealed, `sydeby.view` is the only way out of it, and it gives no name, speed or tool. Two models on
  one card take turns; never call that the same moment.
- `web/replay.js` and `ui.js` also run inside a saved match, alone and offline: they may import nothing else. A saved match,
  an exported run or a log never has a voice's instructions or a machine's name in it.
- A new built-in prompt needs an answer that passes its checks in `data/samples.json`, worked out and not guessed.
- An exam question's wording or seed can't change without making old runs incomparable: change the seed when you do.
- Say when a number is estimated, simulated or someone else's. Never call a difference that could be luck.
- The page (`web/`) must work in the system's web view: no `alert`, `confirm`, `prompt`, `eval` or new tabs of its own, and
  nothing loaded from the internet. Look: seven layers of rock, one open. Maroon is what's active or picked out, greys the
  rest, yellow a warning with a word, bright red only what's running. Edges are cut, never rounded. Plain words, sentence
  case.
- Check with `pytest`, `ruff check gpulab tests`, and by looking: `gpulab demo`.
