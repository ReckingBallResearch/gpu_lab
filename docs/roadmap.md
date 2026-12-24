# What GPU Lab can't do yet

- **Measure true loss (KLD).** That compares a build with the original's own probabilities, which `basalt-bench --quality`
  does with a reference file. Next: read its output into Results.
- **Get a build for you.** Fit says which one to download; fetching it and adding it to the server is still by hand.
- **Start a model server.** It tests the one you run.
- **Know every model.** Fit is worked out for the families in `gpulab/data/catalog.json`. For any other file it's a rough
  estimate from the size, and says so.
- **Compare with everyone.** Runs are shared as files. A public board of measured runs by card would need a home, and a
  way to tell a real run from an invented one.
- **Install without uv.** Signed installers for the Mac and Windows need a developer certificate for each.
