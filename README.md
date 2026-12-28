# GPU Lab

**Find out which build of a language model is best on the graphics card you own.**

The same model now comes cut to many sizes. [STQ](https://github.com/jesdga95/basalt) `.basalt` files go furthest: one
model, one file per size of card. A bigger file loses less of the original; a smaller one fits, or runs faster. Published
figures won't tell you where that balance falls on *your* card, with *your* context length. GPU Lab does, by measuring.

- **Machines** shows what each one has loaded, and lays every build of a model on a card before you download anything: what
  fits whole, what spills into system RAM, and what's too big.
- **Standardize** puts builds through the same speed runs, exam and prompts, one after another, on any of your machines:
  the raw numbers. Published tests, like MMLU-Pro and GSM8K, are fetched when you want them. **Results** compares runs
  question by question, and says when a difference is too small to call.
- **Custom** builds a prompt of your own step by step and puts it to several models at once.
- **SydeBy** sends two models up the same ladder of prompts side by side, at the same moment when you have a card for each.
  They write, reason, build web pages you can run, pass coding tests, build in Blender, and work with real tools over
  [MCP](https://modelcontextprotocol.io). You judge the answers, blind if you like, and play them back at true speed.

It's an app with a window of its own. It runs on your computer, sends nothing anywhere unless you set up
a [results hub](#one-place-for-every-labs-results) of your own, and works with
[Basalt](https://github.com/jesdga95/basalt) or any server with OpenAI's chat API (llama.cpp, vLLM and others).

Made by Recking Ball Research. This is an early version: see [what it can't do yet](docs/roadmap.md).

## Install

| Your computer | Download |
| --- | --- |
| Windows 10 or 11 | [GPU-Lab-Windows.exe](https://github.com/ReckingBallResearch/gpu_lab/releases/latest/download/GPU-Lab-Windows.exe) |
| Mac with an Apple chip (M1 or later) | [GPU-Lab-Mac-Apple-silicon.dmg](https://github.com/ReckingBallResearch/gpu_lab/releases/latest/download/GPU-Lab-Mac-Apple-silicon.dmg) |
| Mac with an Intel chip | [GPU-Lab-Mac-Intel.dmg](https://github.com/ReckingBallResearch/gpu_lab/releases/latest/download/GPU-Lab-Mac-Intel.dmg) |

Nothing else is needed first. The installers aren't signed with a paid certificate yet, so your computer stops them once:

- **Windows** may say "Windows protected your PC". Choose **More info**, then **Run anyway**. It installs for you alone, so it
  doesn't ask for an administrator.
- **On a Mac**, open the file and drag GPU Lab onto Applications. Open it, and your Mac refuses. Then go to **System Settings**,
  **Privacy & Security**, scroll down, and choose **Open Anyway**
  ([Apple's instructions](https://support.apple.com/en-us/102445)).

To see what it does before adding a machine, choose **Look around with pretend machines**. Its numbers are invented.

To update, close GPU Lab and install the new one over it. Your machines, prompts and runs are kept apart from the app, in
`.gpulab` in your own folder, so updating or removing it leaves them alone. Every version is on the
[Releases page](https://github.com/ReckingBallResearch/gpu_lab/releases).

### With uv, or on Linux

This way also gives you the `gpulab` command. You need [uv](https://docs.astral.sh/uv/getting-started/installation/).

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
  machines. Say which file it is, or point the lab at Basalt's config file, and What fits and Results can tell them apart.
- **Or read the key from a file** is better than typing the key: it's read when needed and never saved.

### One place for every lab's results

With the lab on more than one computer, each keeps its own runs. Under **Machines**, **Results hub** also sends them to one place on
your network: give its address and key, and tick the machines whose runs should go. Each finished run follows by itself, the
earlier ones too. While the hub is off, they wait. The hub is a server of your own: [what it's sent](docs/api.md#results-hub) is
written down, so you can make one.

## Standardize: what each test tells you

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

### Benchmarks from the web

Ten to begin with: MMLU-Pro, MMLU, GSM8K, AIME 2026, ARC-Challenge, BIG-Bench Hard, HellaSwag, CommonsenseQA, TruthfulQA and
IFEval. Each shows its source and its license. **Use another dataset** adds any other from
[Hugging Face](https://huggingface.co/datasets) that has a question column and an answer column.

- The questions are fetched once and kept in `~/.gpulab/benchmarks`. The same ones are asked every time, and a longer run
  starts with the shorter one's.
- **Compare your models with each other, not with a leaderboard.** The lab asks a sample, in its own words, without worked
  examples. Models may also have seen a published test in training.
- They're marked by what the answer ends on, never by running anything. For coding and tools, use SydeBy: the published coding
  and agent benchmarks [aren't here yet](docs/roadmap.md).

## Custom

Five steps: what it's for, who the model should be, the task and any text to work from, the shape of the answer, and what a
good answer must have (a word, a number, valid JSON, under so many words, a tool used). It shows exactly what will be sent.
The answers come back beside each other. Keep the prompt to use again, or put it in a SydeBy ladder.

## SydeBy

Pick two models and a ladder: one of the lab's eight (reasoning, writing, everyday work, code, building a page, JavaScript
with tests, using tools, building in Blender), or your own of up to 12 prompts. Six to ten, easiest first, show where two models part.

- **Names covered.** The sides are shuffled on every prompt, and names and speeds stay hidden until you ask for them. After
  that the votes are closed.
- **Names showing.** Both answers appear as they're written.
- **The tally** says how often a split like yours would come up if the two were equally good, and "Too close to call" when
  that's often. With eight prompts, only eight to nothing is a win. Seven to one could be luck.
- **Play it back** at true speed or faster, one prompt or all of them. **Fill the window** leaves only the match, for a
  screen recording. **Save it as a page** makes one file that plays anywhere, offline, without your machines' names.

### Code that runs

Two kinds of prompt have an answer you can run, there in the match:

- **A page.** Both models build the same web page, from a counter to a swinging wrecking ball, and **Run both** shows them
  working side by side.
- **JavaScript with tests.** Each model writes a function, and the lab tries it on cases with known answers. In a ladder of
  your own, write a case on each line, like `"1h30m" => 5400`.

What a model writes runs in a sealed frame inside the app: no network, no files, nothing of the lab's or yours. A test that
goes on too long is stopped. A match saved as a page runs its pages the same way.

### Real tools, over MCP

Under **Tools**, tick what both models may use. They get the same tools and really use them, and the match shows every call
and what came back.

- **The practice shop** comes with the lab: a made-up bike shop with products, orders and customers. Its ladder has eight
  jobs with one right answer each. It can't touch anything real.
- **Ready to add** has three made by others and tried with this lab, each at one exact version: **Files**, **Browser** and
  **Blender**. Adding one fetches it from its makers, so it needs what it names there, like Node.js.
- **Connect an MCP server** takes the command that starts it, its address, or the settings another app uses (the
  `mcpServers` part). At first only the tools the server says just read are on. Switch on others yourself.
- **Each side gets its own.** Every prompt starts the server afresh for each model. Write `{folder}` in a command where it
  wants a folder, and each gets an empty one, kept with the match until you delete it:

```bash
npx -y @modelcontextprotocol/server-filesystem {folder}
```

#### Blender, and other programs that are open

Install [Blender Lab's MCP add-on](https://www.blender.org/lab/mcp-server/), turn on **Allow Online Access** in Blender's
preferences (the add-on won't listen without it, even to this computer), add **Blender** under Tools, and pick the **In Blender**
ladder. Both models work in the one Blender you have open, so they take turns, whatever cards they're on. Before each turn the lab
opens an empty scene. After it, it saves the scene and takes its picture from the same side for both, and the pictures are what you
judge. It won't clear a scene of yours: save your work and choose File, New first.

A model does this by writing Python that Blender runs as you, and
[Blender itself warns](https://www.blender.org/lab/mcp-server/) that nothing guards it. Use a computer without anything on it you
couldn't lose.

Any server that drives an open program needs the same care. Under **It works in a program that's open**, tick that both sides
share it, and give the tool of its own that starts afresh, and one that saves the result. If a `picture.png` is left in `{folder}`,
the match shows it.

#### The browser

Each side gets a clean Chrome of its own, which forgets everything afterwards. It can't open this computer's own pages, GPU Lab
included, or your home network's usual addresses. That's a guard against wandering, not a wall: a device with an ordinary name can
still be reached, and Playwright says of itself that it
[isn't a security boundary](https://github.com/microsoft/playwright-mcp#security). What a web page says can also steer a model, so
don't switch on other tools beside it that could do harm.

#### Before you connect one

A command runs on your computer with your access, so connect only servers you trust, and think before you switch on a tool that
changes things: a model decides when to use it. Servers that need you to sign in on a web page aren't supported yet; a key is.

### Both at the same moment

Two models on two machines are always asked together. On one machine it needs a card for each, and a server that keeps two
loaded. In Basalt that is `max-loaded-models`, and a card of its own for each model
([Basalt's documentation](https://github.com/jesdga95/basalt/blob/main/docs/configuration/models.md)):

```json
{
  "version": 2,
  "models": [
    { "alias": "first", "model": "first.basalt", "gpu": "0" },
    { "alias": "second", "model": "second.basalt", "gpu": "1" }
  ],
  "server": { "max-loaded-models": 2 }
}
```

Otherwise they take turns, and the match says so. The answers are as good a comparison either way. For speed, turns are fairer
when a model spills into system RAM: at the same moment, both would be sharing it.

## Voices: how would another model play your assistant?

A voice is a file with an assistant's own instructions, its tools, and some questions for it. Custom and SydeBy can ask any
model to be that assistant, so you can hear what changes with the model. The tools are never run: a model that calls one gets
the stand-in result the file gives. In SydeBy it can have real tools beside its own.
[The example](gpulab/data/voice-example.json) is a made-up guesthouse's. Bring yours in with **Bring in a voice**. Its instructions stay on this computer, and are left out of everything you save or share.

## How far to trust What fits

What fits is an estimate, and Standardize is the check on it. The sizes come from each file's own header. What a model needs beyond its
file (context, drafting, working memory) follows Basalt's documentation, with a margin. Loss (KLD) and "same next word" are
the figures published in [Basalt's docs](https://github.com/jesdga95/basalt/tree/main/docs), not the lab's own. Each family
in the app links to its sources.

To look inside a file, a folder, or a Hugging Face repository without downloading it:

```bash
gpulab inspect florian862-art/Qwen4-35B-A3B-STQ-Basalt --card 12
```

## Your data

- Everything is in `~/.gpulab`: `machines.json` (readable only by you, since it can hold a key) `lab.db` (runs, matches,
  prompts, ladders and voices), `benchmarks` (questions you've fetched), `mcp.json` (the MCP servers you connect, also
  readable only by you) and `sydeby` (files a match's models made).
- The app goes to the internet only when you ask it to: to look inside a Hugging Face repository, to fetch a benchmark's
  questions (it sends the repository's name and nothing else), or to use an MCP server you connected by its address. What an
  MCP server does by itself is up to that server: the browser goes wherever a model takes it.
- A saved run holds the results, the model and the cards' names. It leaves out your machines' names, your notes, your own
  prompts and voices, and what the models wrote, so it can be shared. Someone else can open it with **Bring in someone's run**.
- A match saved as a page does have its prompts and answers: that's what it's for. It names the tools each model called, but
  not what was sent to them or came back, beyond what the answers themselves repeat.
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

## License

None has been chosen yet, so [the usual copyright rules apply](https://choosealicense.com/no-permission/): you can read
the code here, but not reuse it. Other people's work inside it is listed in [NOTICE.md](NOTICE.md).
