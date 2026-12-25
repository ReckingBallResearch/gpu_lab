# GPU Lab

**Find out which build of a language model is best on the graphics card you own.**

The same model now comes cut to many sizes. [STQ](https://github.com/jesdga95/basalt) `.basalt` files go furthest: one
model, one file per size of card. A bigger file loses less of the original; a smaller one fits, or runs faster. Published
figures won't tell you where that balance falls on *your* card, with *your* context length. GPU Lab does, by measuring.

- **Fit** lays every build of a model on a card, before you download anything: what fits whole, what spills into system
  RAM, and what's too big.
- **Test** puts builds through the same speed runs, exam and prompts, one after another, on any of your machines.
- **Results** compares them question by question, and says when a difference is too small to call.

It's an app with a window of its own. It runs on your computer, sends nothing anywhere, and works with
[Basalt](https://github.com/jesdga95/basalt) or any server with OpenAI's chat API (llama.cpp, vLLM and others).

Made by Recking Ball Research. This is an early version: see [what it can't do yet](docs/roadmap.md).

## Install

You need [uv](https://docs.astral.sh/uv/getting-started/installation/).

On a Mac or Windows:

```bash
uv tool install git+https://github.com/ReckingBallResearch/gpu_lab
```

On Linux, with the window:

```bash
uv tool install "gpulab[window] @ git+https://github.com/ReckingBallResearch/gpu_lab"
```

Then look around with pretend machines and invented numbers:

```bash
gpulab demo
```

Open it for real:

```bash
gpulab
```

Put it among your apps, to open with a click:

```bash
gpulab install
```

`gpulab --browser` uses your browser instead of the window. `gpulab serve` runs only the server, for a computer without a
screen.

## Connect a machine

GPU Lab doesn't run models itself. It talks to the model server you already have. In **Machines**, choose **Add a machine**:

| The server is | Address | Reached over SSH as |
| --- | --- | --- |
| on this computer | `http://127.0.0.1:8080` | leave empty |
| on another machine, open to your network | `http://that-machine:8080` | leave empty |
| on another machine, listening only to itself | `http://127.0.0.1:8080` | `user@that-machine` |

The last is the safest for a server at home: nothing is opened on the network. The lab makes its own SSH tunnel, using the
sign-in you already have, so `ssh user@that-machine` must work without asking for a password.

- **The lab may load and unload models here** is off until you tick it. Off, the lab tests only what is already loaded.
  On, it swaps builds by itself and puts back what was loaded before, even when you stop halfway. Leave it off on a
  machine other things depend on.
- **Which file is each model?** Servers give a name, not a file, and the same name can mean different builds on two
  machines. Say which file it is, or point the lab at Basalt's config file, and Fit and Results can tell them apart.
- **Read the key from a file** is better than typing the key: it's read when needed and never saved.

## What each test tells you

| Test | What it does | Read it as |
| --- | --- | --- |
| Speed | Times conversation, code and a story apart, then the story again after longer and longer prompts | Engines that draft ahead write code much faster than prose, so one figure would mislead |
| Exam | 60, 150 or 360 questions, each with one right answer | How much ability a smaller build lost |
| Drift | The same prompts with no randomness, to see where two builds of one model part | Later is closer. It means nothing between different models |
| Recall | A code word hidden early, midway and late in a long prompt | Whether the context you gave it is usable |
| Tool calls | Whether it calls the right tool with the right arguments, and none when none is needed | Fitness for agents |
| Together | Several requests at once | What each one gets, and what the card gives in all |

The exam's questions are made by rule, not taken from a published benchmark that a model may have seen in training. Every
model gets the same ones. Two runs are compared only where they differ, with
[McNemar's exact test](https://en.wikipedia.org/wiki/McNemar%27s_test): if the split could easily be luck, the lab says
"Too close to call" and suggests a longer exam. With several builds at once, the bar rises to match
([Bonferroni](https://en.wikipedia.org/wiki/Bonferroni_correction)).

The exam compares builds. It isn't a measure of how good a model is in general, and the numbers mean nothing beside
another benchmark's.

## How far to trust Fit

Fit is an estimate, and Test is the check on it. The sizes come from each file's own header. What a model needs beyond its
file (context, drafting, working memory) follows Basalt's documentation, with a margin. Loss (KLD) and "same next word" are
the figures published in [Basalt's docs](https://github.com/jesdga95/basalt/tree/main/docs), not the lab's own. Each family
in the app links to its sources.

To look inside a file, a folder, or a Hugging Face repository without downloading it:

```bash
gpulab inspect florian862-art/Qwen4-35B-A3B-STQ-Basalt --card 12
```

## Your data

- Everything is in `~/.gpulab`: `machines.json` (readable only by you, since it can hold a key) and `lab.db` (the runs).
- The app goes to the internet only when you ask it to look inside a Hugging Face repository.
- A saved run holds the results, the model and the cards' names. It leaves out your machines' names and your notes, so it
  can be shared. Someone else can open it with **Bring in someone's run**.
- The server listens on this computer only. To reach it from another, `gpulab serve --host` needs a token file.

## Build on it

Everything the page does goes through a small HTTP API: [docs/api.md](docs/api.md). To add a test, add a module to
`gpulab/trials/`; [CLAUDE.md](CLAUDE.md) says how the code is laid out.

```bash
git clone https://github.com/ReckingBallResearch/gpu_lab && cd gpu_lab && uv venv && uv pip install -e ".[dev]"
```

```bash
.venv/bin/pytest
```

## Licence

None has been chosen yet, so [the usual copyright rules apply](https://choosealicense.com/no-permission/): you can read
the code here, but not reuse it. Other people's work inside it is listed in [NOTICE.md](NOTICE.md).
