# What GPU Lab can't do yet

- **Measure true loss (KLD).** That compares a build with the original's own probabilities, which `basalt-bench --quality`
  does with a reference file. Next: read its output into Results.
- **Run Python, or whole projects.** Pages and JavaScript run in a sealed frame. Published coding benchmarks (HumanEval,
  SWE-bench) and agent benchmarks need a sealed machine of their own, so model-written code can't touch your computer.
- **Sign in to an MCP server.** One that takes a key works. One that sends you to a web page to sign in doesn't yet.
- **Judge for you.** A third model could score a SydeBy match, but its taste isn't yours, so its score would have to stand
  beside your votes, never in place of them.
- **Hold more than two.** SydeBy is two models at a time.
- **Run two different jobs at once.** One model working in Blender while another browses needs two matches side by side, and only
  one runs at a time.
- **Ask you before each step.** A model's tools run as soon as it calls them, so tools that control a whole computer aren't among
  the ones ready to add.
- **Show a model pictures.** A tool that answers with a screenshot gives the model only the words that came with it.
- **Get a build for you.** Fit says which one to download; fetching it and adding it to the server is still by hand.
- **Start a model server.** It tests the one you run.
- **Know every model.** Fit is worked out for the families in `gpulab/data/catalog.json`. For any other file it's a rough
  estimate from the size, and says so.
- **Compare with everyone.** Runs are shared as files. A public board of measured runs by card would need a home, and a
  way to tell a real run from an invented one.
- **Open without a warning.** The installers aren't signed: that takes a paid certificate from Apple, and one for Windows.
- **Update itself.** It never looks for a new version; you install it over the old one.
