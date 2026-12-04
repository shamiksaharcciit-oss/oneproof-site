# onetrace: developer manual

This manual takes you from knowing nothing about onetrace to recording, verifying and comparing your own pipeline's runs. Jump to any section from the menu, or from **On this page**.

---

## 1. What onetrace is, in one page

When a pipeline runs, whether it's a RAG system, a document processor or an agent, you usually end up with an output and maybe some logs. Later, when someone asks what exactly produced this answer, and whether anything changed since last week, logs are hard to trust and hard to compare.

onetrace makes the pipeline write a **record** as it runs:

- **one receipt per stage** (a JSON file) that says:
  - what the stage read, identified by content digest (sha256);
  - what it wrote, again by digest;
  - which tool did the work (the *instrument*) and exactly how it was configured;
  - how the stage ended: `ok`, `refused` or `error`;
  - its start and end times;
- **a manifest** that chains the receipts together. Each receipt's digest is recorded in order, ending in a **chain head**. Change, remove or reorder any receipt and the chain no longer matches.

Anyone can then check the record, and compare two runs, with tools that don't trust your code:

| Tool | What it answers |
|---|---|
| `onetrace-verify <run>` | Is this record self-consistent and unbroken? |
| `onetrace diff A B` | Stage by stage, where do two runs differ? |
| `onetrace localize A [B]` | Where did things first go wrong: the first unclean stage in one run, or the first difference between two runs, and its cause? |
| `onetrace reproduce <run>` | If I re-run the recorded stages from their recorded inputs, do I get the same outputs? |

### What onetrace does **not** do (read this before relying on it)

- **It does not say your output is true or correct.** It records what happened and lets others check that record.
- **Records are hash-chained; signing (section 17) and anchoring (section 15) are optional.** The chain proves the record hasn't been altered *relative to its own chain head*. Without a signature, the chain alone does **not** show who wrote it. If you need to prove authorship or when the record existed, keep the chain head somewhere independent, such as a ticket, an email or a database you don't control. To show the record existed by a given time, anchor its chain head after the run closes (section 15).
- **`onetrace-verify` checks your output files under `artifacts/` too, when it can recognise their layout.** If the run was written by this SDK (0.1.x), the verifier finds `artifacts/<stage>/<output>` for each receipt's own outputs and reports a `FAIL` naming any that's missing or changed. If there's no `artifacts/` folder, or its layout isn't one the verifier recognises, it reports one `NOT-RUN` row and checks no files. **The summary line can still say `PASS` in that case**, because `PASS` is about the record. If you need the files checked, run `onetrace-verify --require-artifacts`, which turns that `NOT-RUN` into a `FAIL` (section 8.3).
- **The verifier reports "originality: not-run" on every receipt.** That's expected: a receipt can't show when it was written, so on its own the record establishes consistency, not originality. An anchor (section 15) gets a row of its own beside it, which shows the record existed by the time its source attests; not when the run happened.
- The format is **version 0**. It may still change before version 1.

---

## 2. Install

Requirements: **Python 3.10 or newer**. The console (`onetrace-console`) needs Python 3.12 or later and pins the onetrace release it runs on; its own release notes name which. With a newer onetrace, give the console an environment of its own until a console release supports it. Use a virtual environment.

```bash
python -m venv .venv
# Windows PowerShell:  .\.venv\Scripts\Activate.ps1
# macOS / Linux:       source .venv/bin/activate
pip install onetrace
```

This installs two packages:

| Package | Import / command | Role |
|---|---|---|
| `onetrace` | `import onetrace`, command `onetrace` | The SDK: recording, plus the `diff` / `localize` / `reproduce` commands |
| `onetrace-verify` | command `onetrace-verify` | The reference verifier. It uses only the standard library, needs no network, and is installed automatically. |

Check the install:

```bash
python -c "import onetrace; print(onetrace.__version__)"   # 0.11.0
```

To pin exactly what was published, take each file's sha256 from the **Download files** page of the project on PyPI and put it in a requirements file:

```
onetrace==0.4.0         --hash=sha256:<from the PyPI page>
onetrace-verify==0.4.0  --hash=sha256:<from the PyPI page>
```

Then install with `pip install --require-hashes -r requirements.txt`. The hashes can't be printed here, because this manual ships inside one of the files they describe.

Optional extras pin the framework versions the examples were built against:
- `pip install "onetrace[langchain]"`
- `pip install "onetrace[llamaindex]"`
- `pip install "onetrace[langflow]"`

They only install those frameworks. The integration pattern itself is plain Python (section 9).

---

## 3. Five-minute quickstart

Save as `demo.py`:

```python
import json, sys
from pathlib import Path
from onetrace.emit import Instrument, Recorder

QUESTION = "What does the warranty cover?"
CORPUS = [
    {"id": "p1", "text": "The warranty covers manufacturing defects for twelve months."},
    {"id": "p2", "text": "Shipping delays are handled by the logistics partner."},
]

def main(out_dir, run_id):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    corpus_path = out / "corpus.json"
    corpus_path.write_text(json.dumps(CORPUS), encoding="utf-8")

    rec = Recorder(out_dir, run_id=run_id,
                   declared_stages=["retrieve", "answer"],
                   manifest=Path(__file__),          # this file's bytes identify the code
                   policy="fail-closed",
                   anchor_reason="not anchored")

    cfg = {"tokenizer": "lower-split", "top_k": 1}   # an int is fine; see section 5.3

    @rec.stage("retrieve", Instrument("word-overlap", "retriever", "1.0.0", cfg))
    def retrieve(ctx):
        corpus = json.loads(ctx.read_external(corpus_path, "application/json",
                                              name="corpus", trust_class="operator-authored"))
        q = set(QUESTION.lower().split())
        best = max(corpus, key=lambda p: len(q & set(p["text"].lower().split())))
        for k, v in cfg.items():
            ctx.constant(k, v)
        ctx.assertion("candidate_count", len(corpus))
        return ctx.write_json("retrieved.json", best)

    @rec.stage("answer", Instrument("extractive", "answerer", "1.0.0", {"method": "extractive"}))
    def answer(ctx, retrieved_artifact):
        hit = ctx.read_json(retrieved_artifact)
        ctx.constant("method", "extractive")
        ctx.assertion("source", hit["id"])
        return ctx.write_json("answer.json", {"answer": hit["text"], "cited": hit["id"]})

    answer(retrieve())
    rec.close()

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
```

Run it twice, verify one run, and compare the two:

```bash
python demo.py run_a run-a
python demo.py run_b run-b
onetrace-verify run_a          # ... "56 pass, 0 fail, 2 not-run  ->  PASS"
onetrace diff run_a run_b      # "diff: identical", exit 0
```

---

## 4. Core concepts

| Term | Meaning |
|---|---|
| **Run** | One execution of your pipeline, written to one folder. A run folder is **write-once**: onetrace refuses to write into a folder that already holds a run. |
| **Stage** | One named step. You declare the stage names, in order, when the run starts, and the stages must emit in that order. |
| **Receipt** | The JSON record of one stage: `receipts/NN-<stage>.json`. |
| **Manifest** | `MANIFEST.json`: the ordered chain of receipt digests and the **chain head**. It is rewritten after every receipt, and is the run's "last word". |
| **Instrument** | The tool a stage used: id, kind, a pinned version, and its configuration. The configuration is digested, so a config change is always visible. |
| **Artifact** | A file a stage wrote through onetrace. It's stored under `artifacts/NN-<stage>/` and its digest goes in the receipt; `onetrace-verify` checks it there (section 8). |
| **Constant / assertion** | Constants are the settings the stage ran under. Assertions are facts the stage states about its work (a count, a chosen id). Each takes a string, a number or a boolean, recorded as a string (section 5.6). |
| **Trust class** | Where data came from: `operator-authored`, `model-generated` or `externally-sourced`. `secret` is refused, so secrets never enter a record. |
| **Policy** | `fail-closed` or `fail-open`: what happens when a receipt can't be written or verification fails (section 5.8). |
| **Coverage** | Which declared stages have emitted. `complete` only when every declared stage has emitted and no boundary or gap stands. |
| **Boundary / gap** | An honest statement that the record doesn't see past a point (a boundary), or that a receipt is missing (a gap). Either makes coverage `incomplete`. |

---

## 5. Integrating onetrace into your code, step by step

### 5.1 Create one `Recorder` per run

```python
from pathlib import Path
from onetrace.emit import Recorder

rec = Recorder(
    "runs/run-0001",              # out_dir: a NEW folder for this run
    declared_stages=["load", "chunk", "embed", "retrieve", "answer"],
    manifest=Path(__file__),           # the file whose bytes identify your pipeline code
    policy="fail-closed",              # or "fail-open"
    anchor_reason="not anchored",      # optional: why the receipts are unanchored (section 15 anchors a closed run)
    run_id=None,                       # optional; generated if omitted
)
```

| Argument | Required | Notes |
|---|---|---|
| `out_dir` | yes | Created if missing. It must not already contain a run. One process per folder: a lock file enforces this. |
| `declared_stages` | yes | A non-empty list of distinct names, in execution order. |
| `manifest` | yes | A path to a file, usually your pipeline's main module. Its sha256 is recorded as every instrument's `manifest_digest`. `reproduce` uses it to confirm it's re-running the same code. |
| `policy` | yes | `"fail-closed"` or `"fail-open"`. Anything else is refused. |
| `run_id` | no | Your id. If omitted, one is generated: a UTC timestamp plus 8 random hex characters, which sorts chronologically. |
| `anchor_reason` | no | A free-text note, recorded with `anchor.state = "unanchored"`. |
| `instruments` | no | Declare instruments up front, keyed by stage name (5.3). |
| `declared_edges` / `topology` | no | For branching pipelines (section 6). |
| `boundaries` | no | Boundaries known at start (5.9). |
| `verify_pin` | no | Run the verifier automatically on `close()` (5.10). |
| `max_run_bytes` | no | A hard size limit for the run (5.11). |

### 5.2 Wrap each step as a stage

Use the decorator. onetrace passes a **context** (`ctx`) as the first argument. Your other arguments pass through unchanged, and your return value comes back to the caller.

```python
from onetrace.emit import Instrument

@rec.stage("chunk", Instrument("recursive-splitter", "chunker", "2.3.1",
                               {"chunk_size": 900, "overlap": 0}))
def chunk(ctx, doc_artifact):
    text = ctx.read(doc_artifact).decode("utf-8")
    ctx.constant("chunk_size", 900)
    ctx.constant("overlap", 0)
    chunks = split(text, 900)
    ctx.assertion("chunk_count", len(chunks))
    return ctx.write_json("chunks.json", chunks)

chunks_artifact = chunk(doc_artifact)
```

**Stages must run in the declared order.** Calling `answer` before `retrieve` raises `EmissionRefused: stage 'answer' is not the next declared stage (expected retrieve)`.

The same stage can be written without a decorator: `rec.run_stage("chunk", instrument, fn, *args)`.

### 5.3 Describe the instrument honestly

```python
Instrument(id, kind, version, config, rederivable="true", rederivable_note=None)
```

- `id`: your name for the tool, for example `"gpt-4o-mini"` or `"recursive-splitter"`.
- `kind`: its role, for example `"retriever"`, `"llm"` or `"chunker"`.
- `version`: **must pin an exact build.** `""`, `latest`, `current`, `head`, `main` and `master` are refused. Use the library version (`importlib.metadata.version("langchain-core")`) or a model snapshot id.
- `config`: a dict of the settings that affect the output. A **string** is always fine. A Python **`int`** is recorded as its own decimal string, a **`bool`** as `"true"` or `"false"`, and a **`float`** in RFC 8785's number form (the shortest decimal that reads back as the same float), so `3` and `"3"`, or `0.7` and `"0.7"`, produce the same `config_digest` (rule M, section 16.16). NaN and Infinity have no such form and are refused, naming where they were given. Nested dicts and lists follow the same rule at every level.
- `rederivable="false"`: set this when re-running can't reproduce the output, for example a sampled LLM call. Explain why in `rederivable_note`.

If you don't want to repeat instruments at every call site, declare them once:

```python
rec = Recorder(..., instruments={"chunk": Instrument(...), "answer": Instrument(...)})

@rec.stage("chunk")          # no instrument here; it comes from the declaration
def chunk(ctx, ...): ...
```

A run that declares instruments refuses a stage that brings its own, or one that has none declared.

### 5.4 Inputs: everything a stage reads goes through `ctx`

| Call | Use it for | Returns |
|---|---|---|
| `ctx.read_external(path, media_type, name=None, trust_class="externally-sourced")` | a file from outside the run (a document, a config, a prompt file) | `bytes` |
| `ctx.read_memory(data, media_type, name, trust_class="externally-sourced")` | an input already in memory, with no path on disk (a request body, a user query). `name` is required — there's no path to default it from. Digested, never stored, exactly like `read_external`. | `bytes` (the same `data`) |
| `ctx.reference(path, media_type, name=None, trust_class="externally-sourced", digest=None)` | a **large** file you don't need in memory. It's streamed and digested in bounded memory. If you pass `digest=`, a mismatch is refused. | an `Artifact` |
| `ctx.read(artifact)` | an artifact written by an earlier stage | `bytes` (a digest mismatch is refused) |
| `ctx.read_json(artifact)` | the same, parsed as JSON | the object |
| `ctx.read_receipt(node)` | depend on an earlier stage's **receipt**; this is what records an edge in a branching pipeline | the receipt |

`trust_class="secret"` is **refused** on every input path, so a stage can't put a secret's digest into a record. Don't route API keys or credentials through `ctx`.

A value passed to a decorated stage as an argument is recorded as its digest, never its text. A digest of a value that can be guessed (a short PIN, an email address, a key from a small set) can be matched by trying the guesses, so a digest is not a secret's protection: keep such values out of stage arguments, or declare them `secret`.

Reads that bypass `ctx`, such as a direct `open()` or an HTTP call, aren't recorded. That's allowed, but the receipt won't mention them. Put anything that affects the output through `ctx`.

### 5.5 Outputs

```python
art = ctx.write("report.pdf", pdf_bytes, "application/pdf", trust_class="operator-authored")
art = ctx.write_json("answer.json", obj, trust_class="model-generated")
```

- Files are stored under `artifacts/NN-<stage>/<name>` and digested over the stored bytes. `onetrace-verify` checks each one against its receipt (section 8).
- `write_json` writes canonical JSON, so **strings only, no JSON numbers** — this is unaffected by section 5.3's int-acceptance, which is metadata (config/constants/assertions), not your own stored data. Silently rewriting a caller's data is worse than refusing it, so a number here is still refused outright; put numbers in as strings: `"0.87"`.
- `write_json` needs a JSON **object** at the top level. Wrap a list: `ctx.write_json("docs.json", {"docs": docs})`.
- Use `trust_class="model-generated"` for anything an LLM produced. Readers rely on it.
- **State the class on every write.** A `ctx.write` or `write_json` with no `trust_class` records
  `operator-authored`, whatever the content is, and lists `output_trust` in the step's
  `assertions.undeclared`: the class is the default, not one the code stated. A decorated stage's
  unstated output is recorded as `externally-sourced` and listed the same way (16.2).
  `externally-sourced` is the class for content that arrived from outside: documents, passages, a
  prompt that quotes them.
- The name is one file name, stored in the stage's own folder: no `/` or `\`, not `.` or `..`,
  no drive, and nothing Windows would store under another name (a reserved device name such as
  `CON`, `< > : " | ? *`, a control character, a trailing space or dot, over 255 bytes). Any
  other name is refused before anything is written.
- Pass the returned `Artifact` to the next stage and read it there with `ctx.read` or `ctx.read_json`. That's how the chain records where each stage's inputs came from.
- Once the stage has ended, `artifact.path` is the file's location relative to the run folder, for example `artifacts/01-retrieve/retrieved.json`.

### 5.6 Constants and assertions

```python
ctx.constant("top_k", 4)                   # a setting the stage ran under
ctx.assertion("hits", 4)                   # a fact the stage states about its work
```

- Each takes a **string**, a number or a boolean, recorded as a string by the same rule as `Instrument.config` (section 5.3): `512` as `"512"`, `False` as `"false"`, `0.25` as `"0.25"`. NaN and Infinity are refused.
- **A stage that makes assertions must declare at least one constant.** Otherwise you'll get `EmissionRefused: ... assertions [...] declare no constant`. The rule exists so that no stated fact can depend on an unstated setting.

### 5.7 How a stage ends

| Your function… | Receipt `outcome` | What your caller sees |
|---|---|---|
| returns normally | `{"class": "ok"}` | the return value |
| raises `Refusal(reason, detail)` | `{"class": "refused", "reason": ..., "detail": ...}` | `None`; the run continues |
| raises any other exception | `{"class": "error", "status": <type>, "body": <message>, "origin": <instrument id>}` | the exception, re-raised after the receipt is written |

Use `Refusal` when your stage deliberately declines, for example a policy check fails or the input is empty:

```python
from onetrace.emit import Refusal

@rec.stage("answer", instr)
def answer(ctx, hits_artifact):
    hits = ctx.read_json(hits_artifact)
    if not hits:
        raise Refusal("no supporting passages", "retriever returned 0 hits")
    ...
```

### 5.8 `fail-closed` or `fail-open`

This governs what happens if a **receipt can't be written**, or, with `verify_pin`, if **verification fails**:

- **`fail-closed`:** the stage's result is discarded and `EmissionRefused` is raised. A failed verification withdraws the manifest. Use this where a result without a record must not be used, as in regulated, audited or customer-facing flows.
- **`fail-open`:** the result stands. The missing receipt is recorded as a **gap**, and coverage becomes `incomplete`. Use this where availability matters more and a visible hole in the record is acceptable.

Either way, the record never pretends: a missing receipt is written down as missing.

### 5.9 Boundaries and gaps

A **boundary** says the record can't see past a point, for example a stage that calls a third-party system you can't instrument:

```python
rec = Recorder(..., boundaries=[{"name": "answer", "kind": "external service",
                                 "note": "vendor API; its implementation is not visible"}])
# or during the run:
rec.boundary("answer", "external service", "vendor API; its implementation is not visible")
```

**A call through a gateway.** Where a stage's model call goes through a gateway (an OpenAI-compatible proxy, a router
that may choose or swap the model), declare the gateway as a boundary of kind `gateway` on that stage:

```python
rec.boundary("answer", "gateway", "the team's LiteLLM proxy: it may route the call to another model")
```

The record then says that a party outside the run chose or served the model. A step with no model-call record also
names both models on its receipt, `model` (`requested`, `reported`), so a substitution the answer reports shows there;
a gateway that answers as the provider would, naming the model asked for, shows nothing, and the boundary is what says
so.

A **gap** records a receipt you know you failed to write:

```python
rec.gap("embed", "embedding worker crashed before emitting")
```

Both must name a **declared** stage, and both make coverage `incomplete`. They exist so that a record can be honest about what it doesn't show.

### 5.10 Closing the run, and verifying automatically

**Always call `rec.close()`** at the end, in a `finally:` block if stages may raise. It writes the run's close receipt (stage `onetrace.close`, the last in every run's chain; see [the record format](format.md#format-04-every-run-ends-with-a-close-receipt)), then the final manifest, including any gaps or boundaries declared after the last receipt, and runs the verify hook if you configured one. `close(ended_by=...)` says how the run ended, as the close receipt records it: `"exit"` (the default), `"SIGTERM"`, or `"unhandled exception: <class>"`; `@ot.run` passes the class of an exception that left the run function. A run killed before `close()` holds no close receipt:

```python
from onetrace.verify_pin import VerifyPin

rec = Recorder(..., policy="fail-closed", verify_pin=VerifyPin())
try:
    ...stages...
finally:
    rec.close()     # writes MANIFEST.json, then runs onetrace-verify and writes VERIFIER_CALL.json
```

- The verifier's result goes **beside** the record in `VERIFIER_CALL.json` (`result`, `exit`, `rows`, and the sha256 of the verifier files that ran). It is never written into the record itself.
- `VERIFIER_CALL.json` uses two spellings of the third outcome, on purpose. Its own `result` uses the SDK's words and exit codes: `PASS` 0, `FAIL` 1, `NOT RUN` 4. Its `rows` are `onetrace-verify`'s own, which spell it `NOT-RUN`. They mean the same thing; each spelling is its own tool's contract. An `onetrace-verify` exit 2 (`NOT VERIFIED`, or refused, section 10.5) is recorded there as `NOT RUN`, exit 4.
- `VerifyPin(expect_sums="<sha256>")` pins the exact verifier build. A different verifier is not run, and the mismatch is reported.
- `VerifyPin(per_receipt=True)` also verifies after every receipt.
- Under `fail-closed`, a verification failure raises and the run is not declared complete.

### 5.11 Limits, concurrency and async

- **Size bound:** `Recorder(..., max_run_bytes=500_000_000)`. A write that would exceed it raises `StoreExhausted`. That derives from `BaseException`, like `KeyboardInterrupt`, so an ordinary `except Exception` doesn't swallow it. A receipt naming the limit is written for the stage in progress when the bound leaves room for it. The close receipt counts toward the bound but is never refused by it, so a run that reached its bound still closes. `max_run_bytes` itself is refused at construction if it is below the smallest a real receipt for your own declared stages could ever be — measured fresh from your run's own configuration each time, not a fixed number — so a bound too small to hold even that receipt is never accepted in the first place, rather than left to fail later with no receipt and no gap to explain why. A write whose own output already reached disk before the bound stopped it is cleaned up: the bound is a controlled refusal, not a crash, so no orphaned `*.tmp` file is left under `artifacts/`.
- **One process per run folder.** The `.lock` file enforces it. Threads and asyncio tasks inside that process are fine, because emission is serialised inside the recorder.
- **Async stages:**

```python
async with rec.stage("answer", instr) as ctx:
    hits = ctx.read_json(hits_artifact)
    ctx.constant("model", "m-1")
    result = await call_model(hits)
    ctx.write_json("answer.json", result, trust_class="model-generated")
```

---

### 5.12 Finding a run from another system's logs: `ONETRACE_CORRELATION`

A run can hold one value its incoming request carried, so that the run can be found from another system's logs, and
those logs from the run. It is off unless set.

```sh
ONETRACE_CORRELATION=traceparent        # the W3C traceparent's trace id
ONETRACE_CORRELATION=x-request-id       # or the value of one header you name
```

For a run your own code opens, give it the request's headers:

```python
rec = Recorder(..., correlation="x-request-id", request_headers=request.headers)
```

`@ot.run(..., correlation=..., request_headers=...)` takes the same; the run's own `correlation=` wins over the
variable. onetrace-auto's request runs (`ONETRACE_AUTO_PER=request`) read their request's headers themselves.

**What is written:** one member of the run's first receipt, `correlation`: `header`, the setting (`traceparent`, or the
header's name in lower case), and `value`, the trace id or the header's value, where one was read and kept; or
`status`, `not given` where the request sent none (or the run was given no headers), or `not kept: <the rule>`, naming
the rule and never the value. A value is kept where it is at most 128 characters of `A-Za-z0-9._:/@=+-` and of no
credential's shape: a scheme word and a token, a JWT, or 32 or more base64 characters with no separator. A header sent
more than once is not kept.

**Refused names.** A header that can carry a credential is refused, whatever their case: `authorization`,
`proxy-authorization`, `cookie`, `set-cookie`, and any name holding `auth`, `cookie`, `credential`, `key`, `password`,
`secret`, `session`, `signature` or `token`. A refused or malformed setting is said once on stderr, the feature is off
for the run, and the run is written as without it: never another header in its place.

**Nothing is sent outward:** the value is recorded, not propagated to the hosts a run calls.

**Comparisons:** `diff` and `localize` read `correlation` as they read `run_id`: two runs of the same input whose
requests carried different values are not a difference. **The verifiers** give one row, `<receipt>: correlation`:
PASS where the member is of its form in the run's first receipt, FAIL otherwise, naming what is wrong and never the
value. onetrace-verify 0.10 and earlier read a run holding it as they read one without it.

**A correlation value does not show:** that the value is the request's own (it is what the request carried, read as
given); that another system recorded the same value; that a kept value is not sensitive (the shape checks keep out the
credential forms named, not every value an app might put in a header). Which header to name is your choice.

## 6. Branching pipelines (DAGs)

If your pipeline fans out and back in, declare the approved edges between stage names, and run each instance with `run_node`:

```python
rec = Recorder("runs/dag-1", declared_stages=["load", "normalise", "merge"],
               manifest=Path(__file__), policy="fail-closed",
               declared_edges=[{"from": "load", "to": "normalise"},
                               {"from": "normalise", "to": "merge"}])

def normalise(ctx, key):
    ctx.read_receipt("load")                      # records the edge load -> normalise#<key>
    return ctx.write_json(f"{key}.json", {"k": key})

def merge(ctx):
    ctx.read_receipt("normalise#a")               # instances are named stage#instance
    ctx.read_receipt("normalise#b")
    return ctx.write_json("merged.json", {"ok": "yes"})

rec.run_node("load", None, instr_load, load)
rec.run_node("normalise", "a", instr_norm, normalise, "a")
rec.run_node("normalise", "b", instr_norm, normalise, "b")
rec.run_node("merge", None, instr_merge, merge)
rec.close()
```

- Edges are **observed** from `read_receipt` calls and written into the manifest. Each one is checked against `declared_edges` as it happens.
- **With the decorators, the plan is checked before a stage runs** (0.3.0). A stage called with an earlier stage's output along a path `declared_edges` does not hold does not run: its receipt is written with outcome `refused`, the reason naming the path, and the run ends with `EmissionRefused`. Since 0.4.0 (format 0.3) the receipt keeps the link it would have read under `refused.attempted`, not under `inputs`, so the run's edges stay within the plan: `onetrace-verify`'s plan row does not fail, and its row "step held before running" names each attempted path (`route -> tool_b`). A held step tells you the plan stopped something; an off-plan edge in the record (a `Recorder` stage that ran) still fails the plan row. The verbs read a run with a held step as refused, exit 3, "a step was held before running (route -> tool_b)": the run stopped there. Only a refused receipt can carry `refused.attempted`; any other does not verify. Before 0.4.0 the attempted link was kept under `inputs`, so the plan row failed and the run never read `PASS`; a verifier from before 0.4 reads a 0.3 record with a held step as PASS too, without naming the path. A `Recorder` stage that calls `read_receipt` inside its own body is checked when that receipt is written, as before.
- A run that declares `declared_edges` but records no edge (a framework that hands each step a fresh copy of its state, say) gets the plan row `NOT-RUN`, `no edges observed`: the plan was declared and nothing was checked against it.
- A bare stage name that matches several instances is refused as ambiguous. Name the instance.
- On a DAG, `onetrace localize <run>` reports the **set** of earliest unclean nodes, sorted, never a single "first" node.
- Linear and DAG runs are **not comparable** with each other: `diff` reports `not comparable`, with exit code 2.
- **Concurrent stages** (two nodes racing for the same emission lock) are supported; onetrace-verify's own artifact check (section 8) accounts for the race correctly as of 0.1.1 (section 14).

---

## 7. What a run folder contains

```
runs/run-a/
├── .lock                       one-process guard (leave it)
├── MANIFEST.json               the chain: receipt digests in order, and chain_head
├── receipts/
│   ├── 01-retrieve.json        one canonical JSON receipt per stage
│   └── 02-answer.json
├── artifacts/
│   ├── 01-retrieve/retrieved.json
│   └── 02-answer/answer.json
└── VERIFIER_CALL.json          only if verify_pin was set
```

The files you pass to `read_external` stay where they are. The quickstart writes `corpus.json` into the run folder only for convenience.

**What a run folder stores.** Outputs are kept: a run folder holds each stage's outputs, which can include documents, prompts and answers. Inputs are fingerprinted, not stored: a receipt records an input's digest, length and trust class, never its bytes. So treat run folders like logs that may contain sensitive data.

A receipt, abridged:

```json
{"format": "stage-receipt/0.2",
 "stage": {"index": "2", "name": "answer"},
 "instrument": {"id": "extractive", "kind": "answerer", "version": "1.0.0",
                "config_digest": "sha256:…", "manifest_digest": "sha256:…", "rederivable": "true"},
 "inputs":  [{"name": "retrieved.json", "digest": "sha256:…", "trust_class": "operator-authored", …}],
 "outputs": [{"name": "answer.json", "digest": "sha256:…", "bytes": "86", …}],
 "assertions": {"source": "p1", "constants": {"method": "extractive"}},
 "outcome": {"class": "ok"},
 "coverage": {"completeness": "complete", "declared_stages": […], "emitting_stages": […], "boundaries": []},
 "emission": {"policy": "fail-closed", "gaps": []},
 "anchor": {"state": "unanchored", "reason": "not anchored"},
 "time": {"started": "…Z", "ended": "…Z"},
 "prev": "sha256:<previous receipt>", …}
```

---

## 8. Verifying a run

### 8.1 `onetrace-verify`

```bash
onetrace-verify runs/run-a            # a run folder, or a path to MANIFEST.json
onetrace-verify --help                # usage
onetrace-verify --version             # 0.4.0
onetrace-verify --require-artifacts runs/run-a   # also FAIL if the output files can't be checked
onetrace-verify --json runs/run-a     # machine-readable rows and a summary, for a CI gate
onetrace-verify --require-signature runs/run-a                   # FAIL unless a valid signature is beside the run
onetrace-verify --require-trusted --trust trust.json runs/run-a  # FAIL unless it is by a key you trust
onetrace-verify --require-complete runs/run-a                    # FAIL unless every declared stage emitted
onetrace-verify --headers headers.json runs/run-a               # check OpenTimestamps anchors (15.5)
onetrace-verify --tsa-cert tsa.pem --tsa-root root.pem runs/run-a   # check RFC 3161 anchors (15.4)
```

The three `--require-` gates (0.3.0) are for CI; without them nothing changes. Each adds one row after
the records beside the chain, `PASS` or `FAIL`, so a `FAIL` gives exit 1:
- `--require-signature`: `signature required` passes when a valid signature over the chain head is in
  `signatures/`, by any key. A run never signed, or whose `signatures/` was removed, fails.
- `--require-trusted`: also `trusted signature required`, which passes only when a valid signature is by
  a key in `--trust` (it needs `--trust`; without it, a usage error, exit 2). A run re-signed with
  another key fails.
- `--require-complete`: `run complete` passes when the run's last receipt says it is complete: every
  declared stage emitted a receipt. A run that stopped early, or a branch that skipped a declared
  stage, fails, naming the stages that never emitted. A stage that errored did emit, so this gate reads
  coverage, not outcomes. **Optional stages** (since 0.4.0, format 0.3): a stage declared
  `@ot.stage(..., optional=True)`, or listed as `ot.optional("rerank")` in `@ot.run(stages=[...])`,
  may be skipped. The run's receipts name it under `coverage.optional_stages`, and a run that skipped
  one still says `incomplete`, so a verifier from before 0.4 reads it as it always did (its
  `--require-complete` fails such a run: stricter, never looser). onetrace-verify 0.4's
  `run complete` passes when only optional stages didn't emit, and names them ("optional, not run:
  rerank"); a required stage that didn't still fails, by name. A comparison of a run that ran it with
  one that skipped it reads `present in A only (optional)`: a difference in shape, never "same".
  Optional belongs to the stage's declaration: a stage name declared optional in one place and
  required in another is refused. In a run written with `Recorder`, pass
  `optional_stages=[...]`; its stages still run in declared order, and only an optional one may be
  skipped.

An option the verifier doesn't know, a typo such as `--require-signatures` or one from a later
version, is a usage error, exit 2, from 0.3.0. Versions before 0.3.0 ignore options they don't know
and have no gates, so a run would pass them unchecked: in CI, pin `onetrace-verify>=0.3.0` or check
`onetrace-verify --version` first.

`--json` replaces the row-by-row text with one JSON document: `{"rows": [{"result", "name",
"detail"}, ...], "summary": {"pass", "fail", "not_run", "result", "exit"}}`, using the same words
the text rows use. The exit code is the same either way: `--json` changes only how the result
is printed, not what is checked.

It prints one row per check: each receipt's own format, canonical bytes, required members, digests matching the manifest, `prev` links, stage order, coverage, the chain head, and — when it can recognise the run's own `artifacts/<stage>/<output>` layout — every output file against the digest its receipt recorded (section 8.3). It ends with a summary:

```
56 pass, 0 fail, 2 not-run  ->  PASS
```

| Exit | Meaning |
|---|---|
| 0 | PASS: the record is consistent and unbroken |
| 1 | FAIL: at least one check failed, and the `[FAIL]` rows say which |
| 2 | NOT VERIFIED: a receipt's own format is one this verifier doesn't implement, and nothing failed (section 10.5). Also exit 2: refused, when the manifest can't be read or its chain format is unknown (refused by name, never guessed), or no manifest found. |

In human mode it also writes to stderr, before the rows: one summary line drawn only from the rows it computed, which reads `record intact: 2 stages, 2 output files checked`, `record NOT intact: <the first failing row>` (with the number of failing rows when there are several), or `record not verified: <reason>`. After it comes one line for each `FAIL` row, and none for a `NOT-RUN` or `PASS` row: `fix (<row>): <what to do>; see https://oneproof.dev/onetrace/errors.md#<family>`, where the family is the errors page's section for that kind of check: `verify-receipt`, `verify-chain`, `verify-artifacts`, `verify-anchor`, `verify-signature` or `verify-plan`. These lines change nothing else: the rows and the summary on stdout, the exit code, and `--json` (which writes nothing to stderr) are as above. `ONETRACE_QUIET=1` silences them (section 16.18).

`not-run` rows for a receipt's `originality` are normal (section 1). A run with anchors also gets one row per anchor in `anchors/` (15.3): a `FAIL` fails the run like any other, and a `NOT-RUN` ("needs block headers", say) leaves the result as it would be without it, which a line after the summary says. A run with an anchor row also ends with one more line, what an anchor shows and doesn't: "anchors show this record existed by the time the source attests; not when the run happened, that its outputs were correct, or who wrote it." Neither line is printed with `--json`; the first line's count is there, as `summary.records_not_run`. (`onetrace-verify` spells the outcome `NOT-RUN`; the SDK's own verifier, `python -m onetrace.sdk_verify`, and `VERIFIER_CALL.json`'s own `result` spell it `NOT RUN`, section 5.10.) A `not-run` row can also name `run: artifacts`, when there's no `artifacts/` directory at all, or when its layout isn't one this verifier recognises (section 8.3). A `not-run` row never turns the summary into `FAIL`, so read the rows, not just the last line, or use `--require-artifacts`. `python -m onetrace.sdk_verify` checks the output files the same way, and gives the same `run: artifacts` row (`NOT RUN`) when there are none to check; it has no `--require-artifacts`. A `receipt format` `not-run` row is different: that receipt's content was not checked, and it turns the summary into `NOT VERIFIED`, exit 2.

A missing, unreadable or malformed file the manifest names — a removed receipt, a truncated write, a directory where a file should be — gives a `[FAIL]` row naming it, never a Python traceback (fixed in 0.1.1; section 14).

### 8.2 What tampering looks like

Edit a receipt and the verifier fails it, and the chain head:

```
[FAIL   ] receipts/02-answer.json: digest matches the manifest
[FAIL   ] manifest: chain head matches the last receipt
54 pass, 2 fail, 2 not-run  ->  FAIL
```

### 8.3 Output files are checked automatically

As of 0.1.1, `onetrace-verify` reads `artifacts/` itself — you no longer need a separate script. For every receipt's own recorded outputs, it looks for `artifacts/<receipt stem>/<output name>` (the layout this SDK's own `ctx.write`/`write_json` produce), the receipt stem being the receipt file's name without its `.json`, for example `03-answer`:

- **A run with a recognised `artifacts/` layout:** every recorded output must be present with a matching digest, or it's a `[FAIL]` row naming the file. A receipt whose own format this verifier doesn't implement is skipped: its outputs are content it can't read.
- **A run with no `artifacts/` at all, or one whose layout this verifier doesn't recognise** (an older run, or one built by hand rather than through this SDK): one `NOT-RUN` row, `run: artifacts`, naming which case it is. No file is checked. The summary can still read `PASS`, because the record itself checks out.
- **With `--require-artifacts`**, that `NOT-RUN` row becomes a `FAIL` and the exit code is 1. Use it whenever the files matter, for example when someone hands you a run folder, and in CI. Otherwise, deleting the whole `artifacts/` folder would leave the summary at `PASS`.
- **A run that declares it keeps no output files** (since 0.4.0, format 0.3): `@ot.run(..., keep_outputs=False)`, or `Recorder(..., keep_outputs=False)`, records every output's digest and size as before and removes the files when the run closes; its manifest says `outputs_kept: "none"`. onetrace-verify 0.4 reads the declaration: `run: artifacts` is NOT-RUN, "the run declares it keeps no output files", never PASS, and `--require-artifacts` FAILs on it, naming the declaration. A file found beside such a run is not read, so nothing left behind is taken for a checked file. The verbs compare its outputs by digest; what needs the files (a text diff, masking) says the output was not kept.
- **The flag requires the `artifacts/` folder itself.** A run that wrote no output file at all (its only stage errored, say) has no `artifacts/` and fails under the flag; the same error after a stage that wrote an output leaves the folder, whose files are checked, and passes. To gate on whether a run finished, add `--require-complete`.

```bash
onetrace-verify runs/run-a
```

```
...
[FAIL   ] receipts/02-answer.json: output artifact 'answer.json' -- missing from artifacts/
...
55 pass, 1 fail, 2 not-run  ->  FAIL
```

Editing a file under `artifacts/` (or deleting one) now fails the verifier directly — it no longer takes a receipt edit to notice.

---

## 9. Framework integrations (LangChain, LlamaIndex, Langflow)

There is no magic callback. Integration means **wrapping each logical step of your chain as a stage**, so that everything it reads and writes goes through `ctx`. The published source distribution includes complete, runnable examples under `examples/`: `langchain_adapter`, `llamaindex_adapter`, `langflow_adapter`, and `plain_python_control`, a framework-free baseline.

**LangChain, since 0.4.0: `onetrace.langchain`** (`pip install "onetrace[langchain]"`). Importing it registers
encoders for LangChain's own types, so a stage can take or return them and two runs of the same chain
record the same bytes: a message records every field but its `id`, `response_metadata` and
`usage_metadata`, which differ on every call (so its role, tool calls with their ids, invalid tool
calls, a tool message's status and artifact, and `additional_kwargs` are all kept); a prompt value
records its messages; a document its page content and metadata, without its `id`; an LLM result each
generation's text, message and `generation_info` (a finish reason, say), without token counts. A field
not named here as left out is kept. A hosted model gives each tool call a new id on every call, so
with one the model stage is the first difference, as it is for any hosted model. `wrap(runnable, "name", ...)`
makes one Runnable a stage (every `ot.stage` option applies) and returns a Runnable, so an LCEL
chain records one node per step, each linked to the one before it:

```python
import onetrace as ot
from onetrace.langchain import wrap

chain = (wrap(prompt, "prompt", output_trust="operator-authored")
         | wrap(llm, "llm", output_trust="model-generated", rederivable=False)
         | wrap(StrOutputParser(), "parse", output_trust="model-generated"))

@ot.run(stages=["prompt", "llm", "parse"])
def answer(q):
    return chain.invoke({"q": q})
```

**LangGraph, since 0.4.0: `from onetrace.langgraph import stage`**, in place of `ot.stage` on each
node, records which node wrote each key of the state a node is given (section 16, *Lineage through a
framework's state*).

The pattern, using LangChain:

```python
import importlib.metadata as md
from langchain_text_splitters import RecursiveCharacterTextSplitter
from onetrace.emit import Instrument

LC = md.version("langchain-core")          # pin the real installed version

@rec.stage("split", Instrument("RecursiveCharacterTextSplitter", "splitter",
                               md.version("langchain-text-splitters"),
                               {"chunk_size": 900, "chunk_overlap": 0}))
def split(ctx, cleaned_artifact):
    text = ctx.read(cleaned_artifact).decode("utf-8")
    ctx.constant("chunk_size", 900); ctx.constant("chunk_overlap", 0)
    chunks = RecursiveCharacterTextSplitter(chunk_size=900, chunk_overlap=0).split_text(text)
    ctx.assertion("chunk_count", len(chunks))
    return ctx.write_json("chunks.json", chunks)

@rec.stage("answer", Instrument("my-llm", "llm", "model-snapshot-01",
                                {"temperature": 0}, rederivable="false",
                                rederivable_note="hosted model; sampling not reproducible"))
def answer(ctx, prompt_artifact):
    prompt = ctx.read(prompt_artifact).decode("utf-8")
    ctx.constant("temperature", 0)
    reply = llm.invoke(prompt)
    ctx.assertion("reply_chars", len(reply))
    return ctx.write("answer.txt", reply.encode("utf-8"), "text/plain", trust_class="model-generated")
```

Guidelines:

- **One stage per step you'd want to point at** when something goes wrong: load, convert, clean, split, embed, index, retrieve, build the prompt, answer.
- **Version and configuration come from the real objects,** read at run time, never typed in by hand.
- **Mark every LLM output `model-generated`,** and every hosted-model stage `rederivable="false"`.
- **Vector stores and embeddings are usually in memory.** Write what matters as artifacts (ids, scores, the prompt) so that the next stage reads it through `ctx`.

---

## 10. Comparing runs

### 10.1 `diff`: a stage-by-stage ladder

```bash
onetrace diff runs/monday runs/tuesday --out reports/diff
```

```
stage         baseline            candidate           verdict
retrieve      51bd312473c4        51bd312473c4        same
answer        35a281ec6835        9f02c1d7a4be        FIRST DIFFERENCE
```

Each stage gets exactly one of five verdicts, always about the stage's **output**:

| Verdict | Meaning |
|---|---|
| `same` | the output digests match |
| `FIRST DIFFERENCE` | the first stage, in order, whose output differs |
| `downstream` | it differs after the first difference, so the divergence propagated |
| `reconverged` | it matches again after diverging |
| `COULD NOT CHECK` | it can't be evaluated (unknown format, a boundary, an unreadable file). **This is not a pass.** |

A change in an instrument's version or config never changes a verdict by itself. It's shown as an annotation, so a `same` never hides that *how* the output was produced changed.

**On a run recorded with a topology** (0.10), the first difference can be more than one node: every node that differs while nothing it reads from does. The text prints them all on one line, `first difference  left, right   (2 branches)`, and the JSON report lists them under `first_difference_frontier`, which is the answer. The JSON's `first_difference` holds the first of them, as `{stage, instance}` (`instance` where the node has one), or `null` where nothing differs. A straight-line run's object under that key is `{index, stage}`; a graph's has no `index`: each run gives a node its own. Read it only alongside the frontier: where the frontier holds more than one node, show them all. The order is the graph's, not an order in time. Nodes are listed in a topological order of both runs' edges together; where neither of two nodes reads from the other, the one whose receipt comes earlier in its chain comes first (the lower position in either run), then by node id. A receipt's position is the order it was written to the chain, not when its step started or ended: two branches that ran at once can be listed in either order. Before 0.10, a graph comparison's JSON held no `first_difference`.

**The close receipt is not a stage** (format 0.4). A run's last receipt, `onetrace.close`, is set aside before the ladder is built, so it has no row and is never the first difference. When one run closed and the other did not, or both closed with different endings, the line after the verdict says so, before any stage difference: `close: run A closed (exit); run B not closed, its record ends at answer`. The JSON report carries it as `close`. It changes no verdict and no exit code: two runs whose stages all match read `identical` with the line beneath. See [the record format](format.md#format-04-every-run-ends-with-a-close-receipt).

**Different inputs are said first** (0.3.1). When the two runs were given different recorded inputs, the line after the verdict says so and names them: `inputs differ: the runs were given different recorded inputs: q (the intake stage's inputs)`, then that the stages below are compared across different inputs, with the `onetrace match` command that finds a run on the same input (see [runs on the same input](#runs-on-the-same-input-onetrace-match)). A run's recorded inputs, here, are the arguments it was called with: its intake stage's inputs (section 16.3), the job it was given, such as a ticket or a question. An input a stage reads on its own, such as a corpus or a config file, is not one of them: a release changes those, and the ladder compares them stage by stage. A run with no intake stage (a run function without parameters, or a run not recorded with `@ot.run`) records no arguments, and nothing is said. They are compared by digest. The JSON report carries them under `inputs_differ`. The verdicts and the exit code are unchanged, but an `identical` or `identical after masking` verdict on different inputs says so on the verdict line itself, `localize: identical after masking, on different inputs (q)`, and the JSON carries `"on_different_inputs": "true"`: a mask that names the input's own kind of value (a path given as the argument, say) can make two runs on different inputs read the same, and a reader of the verdict alone should not take them for one run.

**The outputs that changed at the end** (0.3.1). When two runs diverge, the report lists each stage nothing else reads from whose output differs, with where its change starts (its origins; see [one output's path](#one-outputs-path-localize---for)), under `end_outputs` in the JSON. The text prints the list as `outputs that changed at the end:` when it says more than the first difference does: more than one such stage, or one whose change starts somewhere else. On a straight line of stages there is one, and it isn't printed. When the origins are more than one stage, the report ranks them (`origins_ranked`): each stage, with how many of those outputs its change reaches. A stage none of whose recorded inputs differs at some origin ("nothing it read differs") ranks above one that was only ever given an input that differs and that no recorded link traces to a stage ("an input it was given differs"), since the second may only be passing on a change from outside the record; then most outputs first. The list and the ranking never change a verdict or the exit code.

#### Release noise: `--mask FILE`

A release changes things nobody needs to look at: a version string, a generated time, the folder a run happened in. `--mask FILE` (0.3.1, on `diff` and two-run `localize`) names them once, so the first difference is one that matters. It is opt-in: with no mask, nothing below applies.

```json
{"format": "onetrace-mask/0.1",
 "settings": ["instrument.version", {"stage": "load", "setting": "assertions.constants.app_version"}],
 "values":   ["timestamp", "uuid", "run-id", "absolute-path"],
 "fields":   [{"stage": "answer", "output": "return.json", "pointer": "/meta/generated_at"}]}
```

- **`settings`:** names as the annotations name them (`instrument.version`, `assertions.constants.<key>`), for every stage or, as an object, for one. A masked setting is left out of the annotations and of the block at the first difference, and listed as `masked at stage …: … (not counted as a change)`.
- **`values`:** from a fixed set only, no free-form patterns: ISO 8601 timestamps, UUIDs, onetrace run ids (both runs' own, and any in run-id form), absolute paths. For paths, each run's own folder is replaced whole first; then every other absolute path (a POSIX path of two names or more, a Windows path from a drive letter) keeps its last name and only the folders above it are replaced, so `/etc/app/prod.yaml` against `/etc/app/staging.yaml`, or the routes `/v1/refund/approve` against `/v1/refund/deny`, still differ. A path whose folders alone differ between the runs (`/opt/models/v1/model.bin` against `/opt/models/v2/model.bin`) is masked, and the report lists it under the mask line, so you can check it is the same file (a path under either run's own folder is masked whole and not listed; paths that share a last name are each listed, paired by the folders they share from the root, and a path with no partner reads `path | -`; the JSON carries up to 100 such paths per output and `folders_masked_count`, the number of all of them, and the text names the rest by count). In text that reads as JSON (one value, or any line that is one, whatever its media type; a string that is itself JSON text is read one level down), values are looked for inside each string as the string holds them, so a path after an escaped newline, or a Windows path with escaped backslashes, is found; a string the mask changes nothing in keeps its bytes. Each is replaced in the output's text with a placeholder, and nothing else about the bytes changes: a change in spacing or key order still differs.
- **`fields`:** JSON pointers inside one stage's output (`output` left out: every JSON output of that stage). An output with fields named is read as JSON, the fields replaced, and compared as JSON, so its key order and spacing are not counted; the row says `as JSON`. A pointer that reaches no value in either run (a key neither has, or one that runs into a string or number before its end, such as a field inside JSON text held in a string) replaces nothing, and the mask line lists it under "masked fields no value reaches in either run".

Receipts hold digests, so a masked comparison reads both runs' kept output files, by size and digest. A stage whose outputs are the same once masked gets the verdict they would have had if equal, and says so: `same  (same after masking (2 values): out.json)`. Never a plain `same`. A mask that replaced nothing hides nothing. An output whose file wasn't kept (`not masked: output not kept`), or isn't text (`not masked: not text`), is compared unmasked. The report's second line names the mask file, its sha256 and how many stages and values it changed; the JSON carries `mask` (file, sha256, rules), `masked` on each row it read, and `settings_masked`. A comparison equal only once masked reads `identical after masking`, exit 0.

**A key one run has and the other doesn't** (a config key a release added with its default, say) is a change, and a mask removes it only when a `fields` pointer names it exactly. The row then reads `same after masking (…), masking a key only one run has: /policy/redaction (only in candidate)`, and the mask line under the verdict lists every such key: masking one says its value doesn't matter, so the report keeps it in view.

**`onetrace mask suggest A B`** prints a candidate mask from two runs' differences: each setting with `version` as a word of its name (`instrument.version`, `assertions.constants.app_version`; never `conversion_rate`) that differs, as one rule when it differs in every stage your code decorated, and each value kind that differs inside a differing kept text output, with where it was seen, and what `diff` would read with it. It writes no mask file: review each line (a version change can be the change that matters), then save it. `--json` prints the mask alone, ready to save. Of fields, only one named like a version that changed is suggested (`/app/version`); which other fields are noise is your call. To help with that call, it lists the fields that differ in each JSON output where the comparison opens a difference, by pointer and how (`changed`, `only in baseline`, `only in candidate`), never by value, under `fields_to_review`. `onetrace doctor` adds a note (never a fix; its exit is unchanged) when the most recent run's outputs hold timestamps, uuids, run ids or absolute paths, naming the stages and the mask line that leaves them out; a fixed date or path in an output doesn't change between runs, so the note says where those values change, not that they always do.

**`onetrace doctor --entrypoint FILE`** (0.3.1) checks that the most recent run under `runs/` was recorded through `FILE`, the file holding the `@ot.run` function production calls. Every receipt of a decorated run records the sha256 of its manifest as its instrument's `manifest_digest`: that file, unless the `@ot.run` passes `manifest=`, in which case pass the file `manifest=` names. A run recorded through a separate runner or test harness records another file's. A mismatch is a fix: another file recorded the run, or `FILE` changed after it, and the fix line says to record a run the way production runs it after your last edit. Without `--entrypoint`, doctor checks nothing of this.

A mask never changes a record, a verifier result, a refusal or a could-not-check. The runs' arguments (the inputs-differ line) are compared by digest and are not masked. `--text` shows the outputs' text as recorded, unmasked.

#### The text that changed: `diff --text`

```bash
onetrace diff runs/monday runs/tuesday --text [--stage NAME]... [--all] [--context N] [--max-lines N] [--no-color]
```

Both runs are verified first. A run that doesn't verify is refused, and no text from either run is shown. A node *differs* when anything compared differs between the runs: its outputs, its inputs, or any setting, the corpus link included. Which nodes are shown:

- **By default:** every `FIRST DIFFERENCE` node, then every node downstream of it, in order. A downstream node whose outputs are the same is shown as one line, `<node>: outputs unchanged (reconverged)`, with its settings line if a setting changed, its corpus link line if the link changed, and no text.
- **`--all`:** also the nodes that differ but aren't downstream of a first difference, for example a stage whose settings changed while its output didn't. Each gets its settings line and no text.
- **`--stage NAME`:** only the named nodes. A name that matches no node is reported.

**Chunk text is opt-in.** A splitting stage that returns `ot.chunks(pairs)` records a chunk index: each chunk's id, document, length and digest, and no text. With `ot.chunks(pairs, keep_text=True)` (or the LangChain adapter's `--keep-text`), each chunk also keeps its text, and `--text` shows a changed chunk's text diff. The text is shown only after checking that the digest of its bytes equals the chunk's digest; otherwise it says `text does not match its digest; not shown`. Run folders store each stage's outputs, so treat them like logs that may contain sensitive data. `keep_text` adds the chunk text to them.

**Input text is opt-in too** (section 16.19). A stage with `keep_inputs` stores that input's text in plain form in `inputs/`. Keep inputs only when you would also keep them in a log. `trust="secret"` inputs are never kept. **Removing the text is allowed:** delete `inputs/`, or one file in it, and the run still verifies, because a receipt holds each input's digest, never its text; `--text` then reads `not kept: file missing` for that input.

**JSON nested more than 200 levels deep,** on either side, is compared as text, not in canonical key order, with the note `nested more than 200 levels deep: compared as text`. The depth is counted from the output's bytes, outside strings, so the cap is the same on every Python and stack.

`--text` never changes a verdict or the exit code. `--json` prints the same comparison as one JSON document, `onetrace-textdiff/0.3`, whose fields and escaping are defined in [the textdiff format](textdiff-format.md).

#### Following a changed corpus link

When the first difference is at a node whose corpus link changed, `--text` follows the link one hop into the two linked ingest runs, under its own heading, `traced into the linked ingest runs: <run id> -> <run id>`:

- **They are found by chain head,** never by name or path, one level down in `--runs-root DIR` (default: the folder holding the baseline).
- **Both are verified first.** One that doesn't verify is named, and nothing from it is shown.
- **They are compared with the same rules,** starting with a sentence such as `started at: load — 1 of 214 documents changed (help-centre/warranty.md); settings unchanged`.
- **One hop only.** If the ingest runs' own corpus link changed, that is named and not followed.
- **When the trace can't be made,** it says why (not found, did not verify, a side with no link) as `COULD NOT CHECK` for the trace alone.

`--no-follow` turns the trace off.

The linked ingest runs' verifier calls are written beside the report, as the two runs' are, under `corpus/baseline/<path>/` and `corpus/candidate/<path>/`, where `<path>` is the run's folder relative to `--runs-root`. For an ingest run that doesn't verify, each call gives only its command, its exit code and the reason line, and none of the verifier's output. A run that isn't found has no calls.

Without `--text`, `diff --follow-corpus` makes the same trace and prints the ingest runs' own ladder of stages and digests after the report. It never shows stored ingest text: that needs `--text`, and the two flags aren't given together. The JSON report carries it under `corpus_trace`:
- `notes`: the plain lines, such as `trace: no corpus link recorded at <node>; …`;
- `traces`: the entries described in [the textdiff format](textdiff-format.md#a-corpus-trace). A traced entry carries `report`, the ingest pair's own `diff` or `localize` report with paths relative to `--runs-root`, in place of `nodes`.

The trace never changes a verdict or the exit code.

### 10.2 `localize`: where it went wrong

```bash
onetrace localize runs/tuesday                        # one run: first unclean stage
onetrace localize runs/monday runs/tuesday --out r    # two runs: first difference and what changed there
```

On one run, an unclean stage is a refusal, an error, or a failed check.

On two runs, the block at the first difference names what changed there:
- the instrument;
- its config and constants;
- the **corpus link** a query run records with `ot.corpus_from`, by digest: `corpus link changed: <digest> -> <digest>`.

The text report heads this block `FIRST DIFFERENCE at stage <n>, '<stage>'`, or `FIRST DIFFERENCE at node '<step>'` on a run recorded with a topology. The JSON report carries it under `cause` (`frontier_causes` on a topology): the key names the first difference, not a cause, and renaming it waits for a minor format version.

`diff` annotates a changed corpus link on every node that carries one, the way it annotates a changed setting.

When nothing recorded differs at the first difference (the same instrument, version and settings), the block says so in one sentence (0.3.0): `nothing recorded differs at '<step>' (same instrument, version and settings)`, whether the step's instrument declares itself not rederivable (a model call, say, whose output can vary on its own), and the next later step with a recorded change, or `nothing recorded changes after it`. On a run recorded with a topology, the next change is one downstream of the first difference (reachable over the observed edges), never a change on another branch.

#### One output's path: `localize --for`

```bash
onetrace localize runs/monday runs/tuesday --for check --out r
```

A release changes many things at once, and the first difference in chain order is often one the output you care about never reads: a version string, a new config key, a reworded document that chunks to the same words. `--for STAGE` (0.3.1) starts from that stage's output instead and asks: where does the change it shows start?

- **The path** is the stage and every stage it reads from, followed back over the links both runs recorded. On a run recorded with a topology, those are its edges. On a run read as linear, they are its receipts' own: a stage reads from each earlier stage whose recorded output it records as an input (by digest), and from a stage a `receipt:` input names. A link either run recorded is followed.
- **A linear stage that can't be traced** by its inputs (it records none, or one no earlier stage produced that isn't marked `externally-sourced` or `operator-authored`) takes every stage before it onto the path, and the report says so: `'check' records no input it can be traced by, so every stage before it is on the path`. A stage that reads something it never recorded can't be followed; the record doesn't show it.
- **The walk** goes back from the stage only through stages whose output differs, over links that carry a difference. A differing stage that no such link leads into is an **origin**: the change starts there (one per branch that changed). A difference on the path that the walk never reaches stopped before the stage (its effect reconverged, as a reworded document does once chunked), and is listed as not reaching it.
- **Which links carry a difference.** A run recorded with `@ot.run(link_parts=True)` records, for each stage, which of its arguments came from which earlier stage, whole or as a part (the `onetrace.links` constant). A link that passed only parts whose recorded digests are the same in both runs carries nothing, and is not followed, unless the stage was also given an input that differs and that no recorded link names (a string or number taken out of a return): that input may have come from the earlier stage, so the link is followed and the stage stays an origin as well, naming the input. Otherwise: a stage that reads `config["policy"]` is an origin of its own change even when another part of the config changed. Without those records, every link from a differing stage is followed, so where two changes meet, a stage that changed and also reads a differing stage, the walk goes on past it; name the noise in a mask to see the second change.
- **An input that differs at an origin.** An origin that was given an input that differs, which no recorded link traces to a stage, says so: the change may come from there. An input the record links, as a part, to a stage the comparison reads as the same once masked (a config section that gained a masked key, say), at the same place in both runs, is not counted. Nothing is matched by value: an input no recorded link names is always counted.
- **The answer** prints first: where the change starts, what doesn't reach the stage, the path with each stage's reading (`same`, `differs`, `COULD NOT CHECK`), and under each origin the recorded change there, or the sentence that nothing recorded differs there. The full ladder follows, as without `--for`; its first differences are the run's, so a stage below a reconverged difference still reads `downstream` there.
- **The stage's own output must differ.** One that doesn't reads `its output does not differ between the runs; nothing to trace`, exit 0. A stage the walk meets that couldn't be checked makes the answer `COULD NOT CHECK`, exit 4, naming it. A name neither run has, or a bare name several instances share, is a usage error, exit 2, naming the choices.

The verdicts are the ladder's own; `--for` only reads them along one output's path, and changes none. The JSON report carries the answer under `for` (`origins`, `not_reaching`, `given_differs`, `path`). The walk is as good as the links the runs recorded: a stage given a value built between stages (a new dict made from two returns), or a string or number taken out of a return, has no link for it, and the walk can stop early there, naming the stage as an origin given an input that differs.

#### Runs on the same input: `onetrace match`

```bash
onetrace match runs/tuesday [--runs-root runs] --out r
```

`match` (0.3.1) lists the runs given the same recorded inputs as this one, so a comparison can be between runs on the same job. It looks one level down in `--runs-root` (default: the folder holding the run), compares each run's arguments (its intake stage's inputs, as above) with this run's by digest, and checks each run that matches with the verifier. Only a run that verifies is listed, newest first by its first receipt's recorded start, each with the `onetrace diff` command that compares it with this one (both paths resolved, as the runs are found, so a linked folder or a Windows short folder name is not mixed with its other form); a run that matches but doesn't verify, or couldn't be checked, is named under `not listed`, with why. Exit 0 when one or more runs are listed, 1 when none, 3 when this run doesn't verify, 4 when it has no intake stage to match on or couldn't be checked. Nothing is read but the receipts.

Each verb prints and writes a carried verifier line that repeats across receipts once, with a count (`[NOT-RUN] originality on 3 receipts -- ...`). `--verbose` prints and writes each line; the JSON report always keeps each.

`localize A B --follow-corpus` follows a changed corpus link one hop, as `diff` does, and reports where the two linked ingest runs first differ and what differs there, after its own report. It never shows stored ingest text (see [following a changed corpus link](#following-a-changed-corpus-link)).

The corpus link is compared on run records only. A query run's retrieval stage is a run record, so the per-document receipts of the two-root form are not compared for a corpus link.

#### A straight-line run against a graph run

A run written with the Recorder API records its stages in a straight line, with no edges; the same
stages decorated record the graph they ran in. When the two declare the same stages, `diff` and
`localize` compare them node by node. A straight-line run's receipts may still record what a stage
read (`ctx.read_receipt`): when they record any read, those reads are its edges, so a stage that
read something else than in the graph run is a difference and `--for` follows the read it recorded;
the line under the verdict says `shape: the baseline records no edges in its manifest (a
straight-line run); its stages are compared under the reads its own receipts record`. Only when it
records no read at all are its stages compared under the edges the graph run recorded, and the line
says `... compared node by node under the edges the other run recorded`. Two runs that declare
different stages are not comparable, as before.

#### How long each stage took: `--durations`

`diff A B --durations` (and `localize A B --durations`) adds a time section: each node's duration
in both runs, read from its receipts' own `time.started` and `time.ended`, and the note "slower"
where the candidate took at least `--slow-factor` times as long (default 2) and at least
`--slow-min-ms` milliseconds more (default 1000). Both conditions, so a stage going from 2 ms to
9 ms isn't called slower. The JSON report carries it under `durations`, every number a decimal
string.

**Timing is a view, never a verdict.** The verdict, the exit code and every other part of the
report are byte for byte what they are without the flag. A run's times depend on the machine, its
load and the network, so a slower note says what the receipts recorded and nothing about why.
A receipt whose times can't be read shows `-`.

#### Many runs side by side: `onetrace drift`

`onetrace drift RUN1 RUN2 RUN3 ... --out DIR` compares each run with the first, exactly as `diff`
compares two (the same verifying, the same mask, the same verdicts), and lays the comparisons side
by side: one line per run with its verdict against the run it was compared with, then one row per
node with the verdict of each comparison. `--against previous` compares each run with the one
before it instead, which shows where a change came in and whether a later run went back.

The exit code is that of the first comparison, in run order, whose exit code isn't 0 (1 diverged,
2 not comparable, 3 refused, 4 could not check), or 0 when every run reads identical. A run the
verifier refuses is named on its line and its comparison reads refused; the other comparisons are
still made. With `--durations`, the time section has one column per run, and every node slower
than in the run it was compared with is listed.

### 10.3 `reproduce`: re-run and compare

`reproduce` re-executes recorded stages and compares their outputs with the record. It needs a **runner file** that says how to run your code:

```json
{"format": "onetrace-runner/0.1",
 "code": "pipeline.py",
 "argv": ["{python}", "-B", "{code}", "{out}"],
 "cwd": "{code_dir}",
 "timeout_seconds": "600"}
```

```bash
onetrace reproduce runs/monday --runner runner.json --out reports/repro          # whole run
```

- `{python}` is the interpreter that is running `onetrace`. Run `reproduce` from the virtual environment that has your pipeline's dependencies installed.
- `{out}` is a fresh folder that `reproduce` chooses. Any further arguments your code needs, such as a run id, go in `argv` as plain strings.
- **Runner format `onetrace-runner/0.3` (0.7)** adds two ways to read the record. `{input:<name>}` in `argv` or `cwd` is the path of a file holding the text of the input `<name>` that the run's first step kept (`keep_inputs`, section 16.19), its digest checked; the file is written beside the report, under `rerun-inputs/`. A param `{"stage": "answer", "field": "config.<key>"}` reads a value from that step's kept configuration (`keep_config`, section 16.21), its file checked against the receipt's `config_kept.digest`. A step that kept no configuration, a key left out, or an input not kept gives no value, and the re-run reads `COULD NOT CHECK`, naming the step. A `0.1` or `0.2` runner that uses either is refused; one that does not reads as before.
- **Re-running a single stage is not available in 0.1.x.** `onetrace reproduce <run> <stage>` is accepted, but it always reports that stage as `COULD NOT CHECK` (exit 4), naming the reason. Reproduce the whole run instead.

- The code's sha256 must equal the recorded `manifest_digest`, and the instrument identity must match exactly. Otherwise the result is `COULD NOT CHECK`, never "close enough".
- Each stage is reported as `REPRODUCED`, `DIVERGED` or `COULD NOT CHECK`.
- Stages marked `rederivable="false"` are expected not to reproduce.

**Steps that act on the world (0.7).** A re-run executes your code again, so a step that sends an email or places an order would do it again. `reproduce` reads each step's `effect_label` in the record before the child starts:
- **A step with no label runs, as it always has.** That is every step of a run recorded before 0.7, and every stage you have not marked. One line names them before the child starts: `this re-run executes 2 steps whose effect is not recorded: fetch, summarise`. The report keeps them as `execution.effect_not_recorded`.
- **A step recorded `write` or `unknown` is not executed.** One line names those steps before the child starts: `this re-run stops before 1 step recorded as write or unknown: send_email (write: declared on the stage); --allow-writes runs it`. The re-run stops before that step's body is called; the step and every step after it read `COULD NOT CHECK  (stopped: ...)`, the summary line adds `stopped: N`, and the exit code is 4. The produced run closes with `onetrace.ended_by` `re-run stopped before send_email: effect write (declared on the stage)`. A step whose receipt holds the draft's `effects` with an entry is stopped before in the same way, whatever its label.
- **`--allow-writes`** runs those steps too.
- Mark a stage with `@ot.stage(..., effect="write")` for a step that acts on the world outside the run, or `effect="read"` for one that does not. The label is recorded on its receipt, basis `declared on the stage`. onetrace-auto labels each hooked call itself.

**The twin: `--config-of` (0.7).** A twin answers "what would this run have given under that run's configuration?":

```bash
onetrace reproduce runs/tuesday --config-of runs/monday --runner runner.json --out reports/twin
```

- RUN's kept inputs (`runs/tuesday`) run once through REFERENCE_RUN's code and kept configuration (`runs/monday`). Every runner param is read from REFERENCE_RUN's record, and each `{input:<name>}` from RUN's.
- The produced run is compared with RUN stage by stage. The report names the first difference and the configuration keys whose kept values differ at that step, as `config.<key>`.
- The produced run carries `rerun` of kind `twin` in every receipt and in the manifest: `of_run`, `of_chain_head`, `config_of_run` and `config_of_chain_head`, and no `writes_allowed`. Like any re-run, it is not an original run and is not counted.
- **A twin starts safe.** It runs a step only where both records and the code label it `read`. Before a step labelled `write` or `unknown`, or with no label, it stops; the close receipt's `onetrace.ended_by` names the step, and where that is the first step to execute, nothing runs. In the twin's process a hooked call that reads as `write` or `unknown` raises `RerunStopped`, and the library is not called. Mark a stage `effect="read"` in its code where running it again has no effect outside the run.
- **It refuses, exit 3, running nothing,** where RUN kept no input the runner names, the code is not given or does not match REFERENCE_RUN, REFERENCE_RUN kept no configuration or left out a key a param reads, either run is itself a re-run or does not verify, or `--allow-writes` or a stage is given.
- A twin shows what REFERENCE_RUN's configuration does on RUN's inputs today, with today's tools and services. They may answer differently than they did when either run was recorded.

**The counterfactual: `--substitute STEP --from B` (0.7).** A counterfactual answers "what would the rest of A have done with B's value at this step?":

```bash
onetrace reproduce runs/monday --substitute summarise --from runs/tuesday --runner runner.json --out reports/cf
```

- A's code runs once, with A's kept inputs and params. Each step before STEP is not run: its body is replaced by A's own kept output. At STEP, B's kept output is put in place. Each file is checked against its digest first. The steps after STEP run.
- "Before STEP" is the order of A's chain. On a DAG, a sibling written before STEP also carries A's own value, so nothing earlier is run again.
- A value is put in place of an `@ot.stage` step only, from the return value it kept: rule V1's JSON, raw bytes, or a numpy array. A value recorded through a registered encoder comes back as its JSON form, not as its own type.
- Each step put in place is labelled `read`, `substituted, not executed`, and reads `SUBSTITUTED` in the report, never compared. The produced run is compared with B at each step after STEP; the report names the steps that came out the same as B, and the first difference.
- The produced run carries `rerun` of kind `counterfactual` in every receipt and in the manifest: `of_run`, `of_chain_head` and `substituted` (`step`, `from_run`, `from_chain_head`, `from_receipt`, `output`, `output_digest`).
- **It starts safe, as a twin does.** After STEP, a step runs only where A's record and the code label it `read`; otherwise the run stops before it, its close receipt naming the step.
- **The exit code.** The run's intake is declared, not re-derived, so it reads `COULD NOT CHECK`, as in any whole-run `reproduce`. A counterfactual of a decorated run therefore exits 4 even where every step after STEP matches B; read the rows after STEP for the answer.
- **It refuses, exit 3, running nothing,** where B kept no output at STEP, A kept none at a step before it, STEP is not a step of A or is the intake, B's outputs at STEP are not A's by name and media type, a step to put in place is a hooked call or did not complete, either run is itself a re-run or does not verify, the code is not given or does not match A, or `--allow-writes`, `--config-of` or a stage is given.
- A counterfactual shows how the rest of the pipeline runs on the value put in. It does not show that STEP made a difference, and its later steps carry their own variation.

The produced run is marked as a re-run: every receipt, the intake and the close included, and the manifest carry `rerun`, kind `reproduce`, naming the run re-run and its chain head, and `writes_allowed` `"true"` with `--allow-writes`, else `"false"`. `onetrace reference make` refuses a marked run, and `onetrace verdict` says on its first line that the run is a re-run and not counted. The replay rule covers recorded steps and hooked calls only: code your pipeline runs outside any stage or hook is not seen and not stopped.

### 10.3.1 A check of a claim: `onetrace check` (0.7)

A check runs one verb to test one claim an explanation makes, and records what came back as a run of its own, so the result is bound to a chain head. It is what the console's "Prove it" button calls.

```bash
onetrace check reproduce runs/baseline runs/candidate --stage split \
    --predicted "equal to the baseline's" --claim sha256:… --out checks/claim-2
onetrace check localize  runs/baseline runs/candidate --predicted split --claim sha256:… --out checks/claim-3
onetrace check diff-text runs/baseline runs/candidate --predicted split --claim sha256:… --out checks/claim-4
onetrace check match     runs/candidate --runs-root runs --predicted PASS --claim sha256:… --out checks/claim-5
```

**The runner for a check of `reproduce`** is declared in onetrace-explain's configuration file (`ONETRACE_EXPLAIN_CONFIG`, else `~/.config/onetrace/explain.toml`), one `[[runner]]` table per pipeline:

```toml
[[runner]]
code = "~/work/pipeline.py"
command = ["python", "pipeline.py", "--from", "{stage}", "--run", "{run}"]
cwd = "~/work"
timeout_seconds = 600
```

- The runner is the one whose `code` file's sha256 equals every step's recorded `manifest_digest`. None matching, or two, is refused, naming them.
- `command` is an argument list, never handed to a shell. It takes two placeholders only: `{stage}`, the node id the check starts from, and `{run}`, the absolute path of the run it re-runs. Any other is refused.
- `cwd` unset is the code's folder; a relative `code` or `cwd` is read from the configuration file's folder. `timeout_seconds` unset is 600.
- The table is read with `tomllib`, Python 3.11 and later. `--runner FILE` gives a JSON runner file in its place, read as `onetrace reproduce` reads one, except that a check does not fill `{input:<name>}`: a runner holding one is refused, exit 3, and nothing runs.

**What a check of `reproduce` does.** It re-runs the candidate from `--stage`:
- The command starts in a new session with the environment the check started with, every `ONETRACE_` variable removed, plus `ONETRACE_RUN_ID`, `ONETRACE_RUNS` and `ONETRACE_RERUN_PLAN`. Nothing else is added, and nothing from the environment is recorded.
- Each step before the stage is put in place from the candidate's kept outputs: its body is not called, and its receipt is labelled `read`, `substituted, not executed`. A run that kept no outputs can't be checked from a later stage.
- Each step from the stage on must be recorded `read`. Otherwise nothing starts, and onetrace prints why, then the filled command so you can run it yourself:
  ```
  Prove it can't run this check: send_email is recorded as write (declared on the stage).
  A check never runs a step that writes, or whose effect is not recorded.
  To run it yourself, on your machine:
    python pipeline.py --from split --run /home/me/runs/candidate
  ```
  In the run, a step runs only where the record's label and the code's both say `read`.
- At `timeout_seconds` the process group is sent `SIGTERM`, then `SIGKILL` 10 seconds later, so nothing the command started is left running.
- The produced run carries the re-run mark, kind `check`, with `from_stage`.

**The check's run** is in `--out`'s `check-run` folder. It holds one receipt of the reserved stage `onetrace.check` and the close receipt. Its constants say what was run and what was predicted, and are fixed in the checking process before the command starts; the record does not show that order, as the receipt is written after the command has ended. Its outputs are the command's `stdout.txt`, the verb's `report.json` and `stderr_tail.txt`. Its assertions `exit`, `result` and `came_back`:
- `as predicted` or `otherwise`, by a fixed table: for `reproduce`, the produced outputs at the stage against the baseline's (`equal to the baseline's`), the candidate's (`equal to the candidate's`), or neither (`differs from both`), by digest; for `localize` and `diff-text`, whether the first difference is the predicted node; for `match`, whether the verifier's reading of the run is the predicted `PASS` or `FAIL`.
- `did not run: <reason>` where the stage reads `COULD NOT CHECK`, the verb refused or could not check, the replay rule stopped the run, or the wall-clock limit was reached. It is never `otherwise`.

`result` is the verb's own raw word, as its report gives it, so a check of `reproduce` on a decorated run reads `COULD NOT CHECK` there, from the run's intake. The check's own outcome is `came_back` against `predicted`, given as the words below.

`onetrace check` prints the result's words first: `confirmed by a check (check 4be1…)`, `not supported by its check (check 4be1…)`, or `the check did not run: <reason> (check 4be1…)`, the check's run named by its chain head. Neither word is a verdict on the run. It exits 0 when the check ran, whatever came back, and 3 when it was refused and nothing ran. A check's run is never a reference: `onetrace reference make` refuses one.

A check runs your own command: onetrace checks the code's identity and passes the stage and the run; it does not know what the command does with them. Code the command runs outside any stage or hook is not seen and not stopped. "Confirmed by a check" says one check's result matched what the claim predicted, on this machine, once; it is not a proof of the claim.

### 10.4 A summary for a pull request: `onetrace summary`

```bash
onetrace-verify --json runs/candidate > verify.json
onetrace diff runs/baseline runs/candidate --out r
onetrace summary r --verify-json verify.json --title "release check"
```

`onetrace summary DIR` (0.3.1) prints a short Markdown summary of what a `diff` or `localize` run wrote in `DIR`, and of `onetrace-verify --json`'s output if you pass it: the verifier's result and any failing row, the comparison's verdict and first difference, and, when the report holds them, the inputs-differ line, the mask used, the `--for` answer, the outputs that changed at the end and the sentence that nothing recorded differs at the first difference. It runs nothing and decides nothing: it repeats the verdicts already reached, and exits 0. Every string taken from a record is shown as inline code, so a record can't add a link, an image, HTML, a mention (`@name`) or an automatic link (a bare URL or address) to a comment; control characters (C0 and C1) are shown as `\xNN`, and format characters (right-to-left overrides, zero-width marks) as `\uNNNN`, so no text is reordered or hidden. The title you pass is escaped for Markdown, with `@` written as an entity. Its first line is the marker `<!-- onetrace summary -->`, so a CI job can find and update its own comment.

### 10.5 Exit codes and reports

| Command | 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| `diff`, two-run `localize` | identical (or identical after masking) | diverged | not comparable, or a mask file refused | refused | could not check |
| `localize A B --for STAGE` | the stage's output does not differ | located on its path | not comparable, or `--for` names no stage | refused | could not check |
| `match` | runs listed | none listed | n/a | refused | could not check |
| one-run `localize` | clean | located | n/a | refused | could not check |
| `reproduce` | all REPRODUCED | any DIVERGED | n/a | refused | any COULD NOT CHECK (none diverged) |
| `onetrace-verify` | `PASS` | `FAIL` | `NOT VERIFIED`, or refused (below) | n/a | n/a |

For `onetrace-verify`, exit 2 is never a pass and never a fail. It has three causes:
- a receipt whose own format this verifier does not implement, with no check failing anywhere. The summary line reads `NOT VERIFIED (receipt format not implemented: N receipt(s))`.
- a manifest whose own chain format it does not implement, or that it cannot read. This is reported as a `[REFUSED]` line before any row.
- a usage error, such as a missing path.

A `FAIL` anywhere always outranks `NOT VERIFIED`, giving exit 1. With `--json`, the exit code is the same, and `summary.result` reads `NOT VERIFIED` or `REFUSED` for the first two causes.

`diff`, `localize` and `reproduce` read every run as `onetrace-verify` does, before anything else (0.3.0):
- a run it shows wrong (its exit 1) is **refused**, exit 3, naming the failing rows;
- a run it could not check (`NOT VERIFIED`, its exit 2) is **could not check**, exit 4, naming the run and the verifier's reason. No verdict is read from a run whose receipts were not all checked, so such a run never reads `identical`. The one format the verbs read on purpose without the verifier implementing it is the preview format (`stage-receipt/0.0-preview`, Appendix C); its runs compare as before, with the line `COULD NOT CHECK — draft-00 checks not performed` carried.

A refusal always wins: a pair with one refused run and one that could not be checked exits 3.

Every command writes a JSON report and a text report into `--out` (default `onetrace-report/`), plus the verifier's rows for each input run. Use `--quiet` to skip printing.

---

### 10.5 Seeing what changed

The repository's warranty example is a help-centre corpus in two versions, where one sentence in `warranty.md` says "twelve months" in v1 and "six months" in v2. Each version is ingested (`load`, `split` with `ot.chunks(..., keep_text=True)`, `index`), and a query pipeline (`retrieve`, `prompt`, `answer`) runs over each, linked to its own ingest run with `ot.corpus_from`. The four runs are in `tests/fixtures/warranty/`. From that folder:

```bash
onetrace diff runs/query-v1 runs/query-v2 --text --no-color
```

prints this before the ladder report (this is the test suite's committed transcript, byte for byte):

```text
first difference: retrieve — output text changed; settings unchanged; corpus link changed; input help_centre changed

== retrieve (FIRST DIFFERENCE)
settings: none changed
corpus link changed: 67ffdb182dfb (ingest-v1) -> 9f88f639a4a5 (ingest-v2)
input help_centre (operator-authored) changed: cec075f03ffe -> 1e4f8fbeaa98; content not stored
--- return.json
hits: 0 entered, 0 left, 0 moved; 1 changed; 1 unchanged
~ hit help-centre/warranty.md#0001 #1 changed: b500694d27e1 -> 5ceb7e1a7fba
  - The warranty covers twelve months from the date of purchase.
  + The warranty covers six months from the date of purchase.
  ~ The warranty covers [-twelve-]{+six+} months from the date of purchase.
    It covers manufacturing faults, not accidental damage.

== prompt (downstream)
settings: none changed
--- return.json
- "Answer from these passages only.\n- The warranty covers twelve months from the date of purchase.\nIt covers manufacturing faults, not accidental damage.\n- You can return an unused item within 30 days of delivery.\nRefunds go back to the original payment method within 5 working days.\nQuestion: How long does the warranty cover?\n"
+ "Answer from these passages only.\n- The warranty covers six months from the date of purchase.\nIt covers manufacturing faults, not accidental damage.\n- You can return an unused item within 30 days of delivery.\nRefunds go back to the original payment method within 5 working days.\nQuestion: How long does the warranty cover?\n"
~ "Answer from these passages only.\n- The warranty covers [-twelve-]{+six+} months from the date of purchase.\nIt covers manufacturing faults, not accidental damage.\n- You can return an unused item within 30 days of delivery.\nRefunds go back to the original payment method within 5 working days.\nQuestion: How long does the warranty cover?\n"

== answer (downstream)
settings: none changed
--- return.json
- "The warranty covers twelve months.\n"
+ "The warranty covers six months.\n"
~ "The warranty covers [-twelve-]{+six+} months.\n"

traced into the linked ingest runs: ingest-v1 -> ingest-v2
started at: load — 1 of 3 documents changed (help-centre/warranty.md); settings unchanged

== load (FIRST DIFFERENCE)
settings: none changed
input help_centre (operator-authored) changed: 5ae58f3b8452 -> bf96196b62ce; content not stored
--- return.json
    },
    {
      "id": "help-centre/warranty.md",
-     "text": "# Warranty\n\nThe warranty covers twelve months from the date of purchase.\nIt covers manufacturing faults, not accidental damage.\n"
+     "text": "# Warranty\n\nThe warranty covers six months from the date of purchase.\nIt covers manufacturing faults, not accidental damage.\n"
~     "text": "# Warranty\n\nThe warranty covers [-twelve-]{+six+} months from the date of purchase.\nIt covers manufacturing faults, not accidental damage.\n"
    }
  ]

== split (downstream)
settings: none changed
--- return.json
chunks: 1 changed, 0 added, 0 removed; 5 unchanged
~ chunk help-centre/warranty.md#0001 changed:
  - The warranty covers twelve months from the date of purchase.
  + The warranty covers six months from the date of purchase.
  ~ The warranty covers [-twelve-]{+six+} months from the date of purchase.
    It covers manufacturing faults, not accidental damage.

== index (downstream)
settings: none changed
--- return.json
        "not",
        "of",
        "purchase",
+       "six",
        "the",
-       "twelve",
        "warranty"
      ]
    }
```

Reading it from the top:

- **The first line is a sentence:** where the runs first differ, whether its output text changed, whether any setting did, and which inputs did.
- **`retrieve` is the first difference.** No setting changed, but its corpus link did, on a line of its own: the query runs read different ingest runs, named by run id once the trace reached them. Its input `help_centre` changed too. An input's name is its parameter's name, so it is spelled as Python spells it; `help-centre/warranty.md` is a document's path, which keeps its own spelling. Inputs are fingerprinted, so only their digests are shown.
- **The changed words are marked** `[-removed-]{+added+}` on a `~` line under each changed line pair, here `twelve` to `six`. A chunk index and a hits list are compared entry by entry, by id.
- **`prompt` and `answer` differ too:** they are downstream of `retrieve`, and their settings did not change.
- **The trace follows the changed corpus link one hop** into the two ingest runs, verified first, and compares them the same way. It starts at `load`, where one of three documents changed, and shows the sentence changing in `warranty.md` and then in its chunk.

**Which settings a comparison names.** A setting is named, with both values, only when it was recorded with `ot.constant()` (16.14): `constants.temperature: 0.2 -> 0.7`. A stage's instrument config is recorded as one digest, so when it changes the comparison says `instrument.config_digest` changed, not which key. To see a setting by name in `diff --text`, in its JSON and on the console's Compare page, record it with `ot.constant()`. A changed tool (`instrument.id`, `kind` or `version`) is counted on the `settings:` line too.

The same comparison is available as one JSON document with `--json`. Its fields are described in [the textdiff format](textdiff-format.md), and its JSON Schema is `docs/textdiff-format.schema.json`.

What this does not claim:
- *The text diff shows what recorded outputs contained. It does not say why they changed, or that either version was correct.*
- *Inputs are fingerprinted, so their content is not shown.*

## 11. Using onetrace in CI

```yaml
# example: fail the build if the pipeline's record is broken or its output drifted
- run: python pipeline.py runs/ci run-ci-${{ github.run_id }}
- run: onetrace-verify --require-artifacts runs/ci
- run: onetrace diff baselines/golden runs/ci --out reports/diff   # exit 1 means the output changed
```

Keep a known-good run as `baselines/golden`. When a change is intended, regenerate the baseline in the same pull request, so the diff is reviewed rather than hidden. `onetrace-verify --require-artifacts` checks your output files too, and fails if they can't be checked (section 8.3), so no separate script is needed.

---

## 12. Common errors and what they mean

| Message (abridged) | Cause | Fix |
|---|---|---|
| `emission policy must be declared as one of ('fail-closed', 'fail-open')` | missing or misspelled `policy` | pass one of the two |
| `... already holds a run; a record is never overwritten` | the output folder holds a finished run (`close()` releases `.lock`, so reopening it reads as this, not as a lock conflict) | use a new folder per run |
| `another process already holds this run folder` | a second process genuinely still emitting into that folder, or a stale `.lock` left by a process that crashed before calling `close()` | one process per folder, and a fresh folder per run |
| `stage 'X' is not the next declared stage (expected Y)` | stages ran out of declared order | call them in the declared order, or fix `declared_stages` |
| `version 'latest' does not pin a build` | an unpinned instrument version | use the exact library version or model snapshot |
| `... nan is not a number that can be recorded (NaN and Infinity have no RFC 8785 form)` | NaN or Infinity in a config, constant or assertion | record what it stands for as a string (`"unbounded"`), or leave the setting out |
| `JSON number at $.… : use a decimal string` (`write_json` only) | a number in a `write_json` payload | convert it to a string: `str(x)` |
| `write_json needs a JSON object at the top level` | a list or a string passed to `write_json` | wrap it in an object |
| `assertions [...] declare no constant` | assertions with no `ctx.constant` in the stage | declare the constants the stage ran under |
| `trust class 'x' is not one of (...)` | a wrong trust class | use `operator-authored`, `model-generated` or `externally-sourced` |
| input refused as `secret` | `trust_class="secret"` | keep secrets out of the record entirely |
| `StoreExhausted` | `max_run_bytes` reached | raise the bound, or write less |
| `max_run_bytes=... is below ..., the smallest a real receipt for this run's own declared stages could ever be` | the bound was set below what even one error receipt needs, measured from your own run at construction | raise the bound to at least the number named |

---

## 13. API summary

```python
import onetrace
onetrace.__version__                         # "0.11.0"
onetrace.digest(path_or_bytes) -> "sha256:<hex>"
onetrace.current_stage()                     # the running step's context (its .name, its .write_json), or None
onetrace.model_from(run, stages=[...], serve_stage=None)   # a model link, in the corpus-link form (16.20)
onetrace.RerunStopped                        # raised in a re-run before a step it stops before (10.3); a BaseException

from onetrace.emit import (Recorder, Instrument, Refusal,
                           EmissionRefused, StoreExhausted, current_run, current_stage)
from onetrace.verify_pin import VerifyPin

Recorder(out_dir, declared_stages, manifest, policy, anchor_reason=None, run_id=None,
         topology=False, declared_edges=None, boundaries=None, instruments=None,
         verify_pin=None, max_run_bytes=None)
  .stage(name, instrument=None, instance=None, effect=None)   # decorator, or `async with`
  .run_stage(name, instrument, fn, *args, **kw)
  .run_node(name, instance, instrument, fn, *args, **kw)
  .boundary(name, kind, note=None)
  .gap(stage, reason, kind="unwritten receipt")
  .close()
  .run_id                                             # the id in use

Instrument(id, kind, version, config, rederivable="true", rederivable_note=None)

ctx (StageContext):
  .read_external(path, media_type, name=None, trust_class="externally-sourced") -> bytes
  .read_memory(data, media_type, name, trust_class="externally-sourced") -> bytes
  .reference(path, media_type, name=None, trust_class="externally-sourced", digest=None) -> Artifact
  .read(artifact) -> bytes          .read_json(artifact) -> object
  .read_receipt(node) -> dict
  .write(name, data, media_type, trust_class="operator-authored") -> Artifact
  .write_json(name, obj, trust_class="operator-authored") -> Artifact
  .constant(key, value)             .assertion(key, value)   # value: str, int, float or bool (rule M)
  .corpus_manifest(digest, member=None, preimage=None, proof=None)

Refusal(reason, detail=None)        # raise inside a stage to decline

VerifyPin(verifier=None, expect_sums=None, per_receipt=False)
```

Commands: `onetrace-verify [--require-artifacts] [--json] [--headers FILE] [--tsa-cert FILE --tsa-root FILE] [--trust FILE] [--require-signature] [--require-trusted] [--require-complete] <run>`, `onetrace anchor <run> --source rfc3161|opentimestamps` (section 15), `onetrace diff A B`, `onetrace localize A [B]`, `onetrace reproduce <run> [stage] --runner R`. The common options are `--out`, `--quiet`, `--stages` and `--verifier`. `onetrace-verify -h`/`--help`/`--version` print usage and the version and exit 0.

---

## 14. Known limitations

- Records are **hash-chained**; signing (section 17) and anchoring (section 15) are optional. Without them, the chain alone does not show who wrote a record. To show a record existed by a given time, anchor its chain head (section 15); otherwise keep the chain head somewhere independent.
- Framework "adapters" are worked examples in the source distribution, not importable modules.
- The format is version 0 and may change before version 1. Every record carries its format version. The manifest's own chain format is checked, and an unknown one is refused by name, never guessed. **A receipt's own format was not checked in 0.1.1** (0.1.0 behaved the same): only its presence was checked, not its value. **From 0.1.2 it is checked.** A missing format, one that is not a string, or one that is not a `stage-receipt/<major>.<minor>` label is a `FAIL`. A version this verifier doesn't implement (a major other than 0, or a minor that isn't ASCII decimal digits) gets one `NOT-RUN` row naming it: that receipt's digest against the manifest and its chain link are still checked, but none of its content is (canonical form, fields, originality, output files). The summary then reads `NOT VERIFIED (receipt format not implemented: N receipt(s))` and the exit code is 2, unless a check failed anywhere, which gives `FAIL` and exit 1 (section 10.5).
- `onetrace-verify`'s artifact check only applies when it can recognise a run's own `artifacts/<stage>/<output>` layout. A run built by hand, or with a different layout, reads `NOT-RUN` for its files (section 8.3). Receipts don't record where an output file is stored, so the check depends on this SDK's folder convention; a later format version will record the path.
- `reproduce` re-runs whole runs only (section 10.3).
- Licence: Apache-2.0.

### Fixed since 0.1.0 — if you have run folders from 0.1.0

- **`onetrace-verify` did not check `artifacts/` files at all** in 0.1.0; as of 0.1.1 it does (section 8.3). This makes the verifier **stricter**, not looser: a run whose output files were edited or deleted after the fact, which passed under 0.1.0, now correctly fails.
- **A concurrent pipeline's output files could land under the wrong numbered folder** in 0.1.0: `ctx.write`'s target directory was chosen from a stage's provisional position, before the real one was decided under the lock, and the two could disagree once two stages genuinely raced. The receipts themselves were never affected — only where the output *files* ended up on disk. **If you have run folders emitted concurrently by 0.1.0**, re-verifying them under 0.1.1 may now show `[FAIL]` rows naming misplaced output files that 0.1.0's own verifier could not see. This is 0.1.1 correctly reporting a real, pre-existing mismatch, not a new defect in the run itself.
- **`onetrace-verify -h`/`--help` were previously treated as a path**, and a run with a missing or malformed receipt file made it stop with a Python traceback instead of a clean `[FAIL]` row. Both are fixed in 0.1.1: usage/version print and exit 0; any file problem the manifest names gives a `[FAIL]` row (or, for the manifest itself, `[REFUSED]`), never a traceback.
- **`reproduce` could not run your code from a virtual environment on Linux or macOS.** `{python}` resolved the venv's interpreter link to the system Python, which doesn't have your packages, so every stage read `COULD NOT CHECK`. Fixed in 0.1.1: `{python}` is the interpreter running `onetrace`, exactly as invoked.
- **A config, constant or assertion value had to be a string**, including numbers (`"3"`, not `3`) — a JSON number anywhere in a receipt was refused outright. As of 0.1.1, a Python `int` is accepted directly and recorded as its own decimal string (section 5.3); as of 0.2.0, a `bool` and a `float` are too (rule M, section 16.16). `write_json` payloads are unaffected: a number there is still refused, now with a clearer message naming the output.

## 15. Anchoring a run

`onetrace.anchor.add_anchor(run_dir, record)` stores each anchor as its own file, `anchors/<n>.json`, beside the run's receipts. The writer holds `anchors/` open while it links the record in and reads it back, and it reports a record stored only when it has confirmed that the record is there, in this run's folder, with the bytes it wrote. If it can't confirm that, it says so ("stored as N.json; could not confirm it landed in this run"), and you should check the folder before relying on it. It never reports a record stored that it hasn't confirmed.

### 15.1 Run folders on a network share

- **An SMB share of an NTFS volume (Windows):** anchors are stored and confirmed. This was measured through the loopback admin share (`\\localhost\C$`). Windows can't open a file by its id over SMB, so the writer opens the stored name relative to the directory it holds. Over SMB the server resolves that "relative" open by path; what keeps it safe is that the writer then checks the file it opened is the file it wrote, by its file id.
- **The limit over a share.** Over a network share, someone who can write to the run folder on the server during the write can make the record land in another run. The writer then reports that nothing is claimed, and the stray record reads FAIL there. On a local disk this can't happen. To anchor a run folder that others can write to, anchor a local copy of it.
- **A ReFS volume, local or shared:** not measured. A record there may not be confirmed: the writer refuses to confirm a file whose id is wider than 64 bits, which ReFS can use.
- **A share without hard links** (for example WSL's `\\wsl.localhost\...` share): the record is refused before anything is claimed, because the writer needs a hard link so that no reader ever sees a partial record.
- **Other SMB servers** (for example Samba) haven't been measured. If the writer can't confirm a record there, it says "not confirmed", never "stored".

### 15.2 Someone else writing in the run folder at the same time

The writer links the file it wrote itself, not whatever is at the temporary file's name. On Windows the link is made from the file's own handle, and while the writer holds it, the temporary file can't be renamed away. On Linux the link is made through `/proc/self/fd`.

On Windows, someone can make the stored record a reparse point after it is written, which keeps the file's id. The verifier then reads the record as FAIL. If the reparse point is set before the writer reads the record back, the writer says "stored as N.json; could not confirm…", naming the reparse point: it doesn't report that record stored. If it is set after the read-back, the writer reports the record stored, and only the verifier's FAIL shows it.

On a system without `/proc/self/fd` (macOS, for example), the temporary file is linked by its name. Someone with write access to the run folder during the write can then put a copy in its place. The writer detects this and refuses with "nothing is claimed", but the copy stays in `anchors/`. This behaviour was measured on Linux with the `/proc` route turned off; macOS itself hasn't been measured. **Anchor a run folder that nobody else is writing to.**

### 15.3 What the verifier reports for an anchor

Each file in `anchors/` gets one row, beside the receipts' own rows. It reads PASS, FAIL or NOT-RUN, with its reason:

- **PASS:** the proof is valid, it commits to this run's chain head, and it comes from the source you pinned.
- **FAIL:** something is shown to be wrong. The verifier's result is then FAIL.
- **NOT-RUN:** a check that can't be computed here. It is never a pass, and it leaves the verifier's result as it would be without the anchor. The reasons are:
  - "needs block headers": an OpenTimestamps proof, with no header file for its block;
  - "pending: not yet in a block": an OpenTimestamps proof the calendar hasn't put in a block yet;
  - an operation or attestation this verifier can't compute, named;
  - a `method` this verifier doesn't implement, named;
  - without `onetrace-verify[crypto]`, the install line.

**The order of the checks is fixed.** The record's structure, its size and nesting caps, and its binding to this run's chain head always come first, with or without the extra and whatever the method. A failure there is FAIL. So a malformed record, or one for another run, is never shown as NOT-RUN.

**The record's format is `stage-receipt-anchor/0.1`.** A record written as `onetrace-anchor/0.1`, the name before 0.2.0, is FAIL, and the row's `fix:` names the new one.

**`asserted_time`** is the time the proof attests:
- it is `null` while the proof attests no time yet (a pending OpenTimestamps proof), and only then;
- `null` beside a proof that attests a time is FAIL, and so is a time beside a proof that attests none;
- any RFC 3339 time with `Z` or a UTC offset is accepted, and times are compared as instants: `2024-09-22T12:13:20+02:00` and `2024-09-22T10:13:20Z` are the same time.

**onetrace's own record shape.** The approved −01 text leaves these open; this is what onetrace writes and accepts:
- **`source`** is `{"tsa_certificate_sha256": "<64 lowercase hex>"}` for `rfc3161`, and `{"calendars": ["https://…", …]}` (a non-empty list) for `opentimestamps`. For a method it doesn't implement, the verifier doesn't read `source`.
- **Strictness:**
  - a member the record format doesn't define is FAIL;
  - a file in `anchors/` that isn't named `<n>.json` (n from 1, no leading zero, lower case) is FAIL;
  - an `anchors/` that is a link (a symlink or a junction) is FAIL, and nothing in it is read.

### 15.4 Anchoring with RFC 3161 (a time-stamp authority)

An RFC 3161 time-stamp service (TSA) is the method to use where no outside calendar can be reached: its answer is checked against the service's certificate with no network call. With no outside access, point `--tsa-url` at a time-stamp service you run yourself and pin its certificate; onetrace has none built in. It needs the `[crypto]` extra (15.6).

```
onetrace anchor runs/<run_id> --source rfc3161 --tsa-url https://tsa.example/tsr \
    --tsa-cert tsa.pem --tsa-root root.pem
```

- The request is a time-stamp query over the chain head: SHA-256 over its 32 raw bytes, with a nonce. This is the only onetrace command that contacts a network, and only when you run it.
- Before anything is stored, the TSA's answer is checked the way the verifier will check it, against the certificate and root you pinned. An answer that isn't granted, carries another nonce, is for another chain head, or doesn't verify is refused, with nothing stored and a `fix:` line.
- The record keeps the TSA's answer byte for byte, names the pinned certificate by its sha256, and carries the token's own time as `asserted_time`.
- Exit status: 0 stored, 1 refused (nothing stored), 2 a usage error (nothing asked of any source), 3 stored but not confirmed (15.1, 15.2). For `--upgrade`, 0 also when every upgrade is already stored and nothing is still pending (it names the record that holds it, and stores nothing).

To check the anchor, pin the same certificate and root:

```
onetrace-verify runs/<run_id> --tsa-cert tsa.pem --tsa-root root.pem
```

Without them, the row reads NOT-RUN: "needs the TSA certificate and root you trust". Some TSAs built on OpenSSL send their certificates in an order the parser refuses. The verifier puts only that set in order (it is not covered by the TSA's signature), and the row says so: "certificate set re-ordered, unsigned; signature unaffected".

### 15.5 Anchoring with OpenTimestamps (public calendars)

OpenTimestamps is public and free. A proof is first pending, then, after some hours, completed in a Bitcoin block. It needs no extra to write.

```
onetrace anchor runs/<run_id> --source opentimestamps \
    --calendar https://a.pool.opentimestamps.org --calendar https://b.pool.opentimestamps.org
```

- A random nonce is added to the chain head before it is hashed and sent, so a calendar never sees the chain head itself. No calendar is built in.
- The pending record reads NOT-RUN, "pending: not yet in a block".
- Later, complete it:

  ```
  onetrace anchor runs/<run_id> --source opentimestamps --upgrade --headers headers.json
  ```

  The completed proof is stored as a new record; the pending one is kept, since a record is never rewritten. Its `asserted_time` is the block's time, from your header file. You learn which block to fetch only once a calendar has completed the proof: if that block isn't in your header file yet, `--upgrade` stores nothing and names its height. Add that block's header and run it again. Every upgrade is checked before any is stored, so a refusal stores nothing. An upgrade already stored is named and not stored again; that exits 0 only when no proof is still pending.
- A header file is a JSON object mapping each block height (decimal) to its 80-byte header as 160 lowercase hex characters. It is your trust (see `non-claims.md`).
- To check a completed anchor:

  ```
  onetrace-verify runs/<run_id> --headers headers.json
  ```

  Without a header file, the row reads NOT-RUN, "needs block headers". The block's time is Bitcoin's own and can be up to two hours off: Bitcoin's own consensus rule allows a block's timestamp that much leeway. So an `asserted_time` within two hours of it agrees.

`onetrace diff` and `onetrace localize` show each run's anchors as an annotation (`anchoring [side]: …`). An anchor never changes a stage's verdict or the exit status.

### 15.6 The `[crypto]` extra, pinned

Anchor checks, and RFC 3161 anchoring, need one extra: `pip install "onetrace-verify[crypto]"` (or `onetrace[crypto]`). Its dependencies are pinned exactly, and `requirements-crypto.txt` beside each `pyproject.toml` lists every file of each by its sha256. For a hash-checked install:

```
pip install --require-hashes -r requirements-crypto.txt
pip install --no-deps onetrace-verify
```

Without the extra, each anchor still has its structure, size limits and chain-head binding checked; a failure there is FAIL, and only then does it read NOT-RUN, "install onetrace-verify[crypto] to check anchors".

## 16. Decorators

`@ot.run` and `@ot.stage` record a pipeline from two decorators, over the same Recorder described
above. This section grows with them; what is documented here is what is built.

### 16.1 What a decorated stage stores

Each call of a decorated stage is one node. Its arguments are recorded as inputs, named by
parameter. Its return value is stored as the node's output artifact, so a later comparison can
show what changed in it, not only that it changed:

- **`bytes`** (or `bytearray`) are stored exactly as returned, as `return.bin`, media type
  `application/octet-stream`.
- **Any other value** is stored as `return.json`, media type `application/json`, in the decorated
  values' encoding: RFC 8785 JSON, with numbers allowed (floats in their shortest round-trip form,
  integers up to 2^53 - 1), keys in a fixed order and no whitespace. This is not `ctx.write_json`'s
  form, which refuses numbers: the two encodings are kept apart on purpose.
- **A value neither covers** (an object with no registered encoder) stops the stage with
  `UnencodableValue`, naming the stage, the parameter and the type. It is never stored as
  `repr()`.

An argument that is an earlier stage's return value, passed on unchanged, is recorded as an edge
from that stage (`receipt:<stage>`), not as a second copy of the value.

**Stages link only when the same object is passed on whole; with `link_parts=True`, also a dict or
list inside it** (0.3.1). The link is made by identity: the argument must be the very object the
earlier stage returned. With `@ot.run(link_parts=True)`, a dict or list that is itself part of that
return (`config["policy"]`, `ctx["facts"]`, `rows[0]`, to three levels down) links too; it is
recorded twice, the edge from that stage and its own value under the parameter's name, and each
stage records which of its arguments link where, whole or at which JSON pointer (the
`onetrace.links` constant), so a comparison can tell which links carry a difference. A link says the
stage was given the same object an earlier stage returned, not where that object was made: a
module-level dict that one stage returns inside its result and another is given directly reads as
coming from the first. Anything made from a return is a new object, recorded as an ordinary input
with no edge: a slice, a copy or `list(x)`, a dict built from two returns, an equal value built
elsewhere, and any string or number, even one taken out of a returned dict (Python shares those
between unrelated places, so they are never linked). To keep a link for one of those, pass the
containing dict on and take the value inside the next stage. Part links are off by default: runs
recorded with and without them differ in their links, so turn it on for a baseline and its
candidates together (a comparison of one of each says so once, `links: the baseline records part
links …`), and approve an approved plan (`declared_edges`) again from a run that records
them.

**Trust through containers** (0.4.0, with `link_parts=True`). A part of an earlier return is
recorded with the trust class of the return it came from (that stage's `output_trust`), not the
receiving stage's `trust=`, so a `model-generated` answer passed on as a part stays
`model-generated` in the record. An argument your code built, a state dict or a prompt bundle, keeps
the stage's own class, and the constant `onetrace.held` names each earlier return, or part of one,
it holds: `[parameter, pointer in the argument, stage, pointer in that stage's return, class,
digest]`, found by identity to three levels and at most 5,000 dicts and lists, with an edge to each
stage named. Where the search stops short (more containers than that, or dicts and lists nested
deeper), `onetrace.held_cut` reads `"true"` and `diff` and `localize` say so in a `note:` line under
the verdict: a value held beyond it is not named. A held value whose digest
changed between two runs reaches its producer in `localize --for`. `onetrace doctor` notes a stage
declared `operator-authored` whose input holds `model-generated` values; its exit is unchanged.
As for part links, only dicts and lists are found, never an equal value made elsewhere, and a
string taken out of a return and put in a state is a new value: keep model text inside a dict
(`{"text": …}`) to keep it traceable.

**Lineage through a framework's state** (0.4.0). A LangGraph node is given the graph's state, a
dict the framework builds afresh for each node, so nothing it is given is the object an earlier node
returned and no edge is recorded. Decorate its nodes with `from onetrace.langgraph import stage`
instead of `ot.stage` (every option is the same): each node then records an edge from the node that
last wrote each key of the state it is given, and the constant `onetrace.state` lists each key with
its writer, the writer's output class and the key's digest. A node writes a key when its returned
mapping holds that key with a value different from the one it was given, so a node that returns the
whole state writes only what it changed. A key the framework combines (a reducer, such as
`Annotated[list, operator.add]` appending messages) keeps a row for every node that wrote it since it
was last replaced, since each one's update is in the value the next node reads; a key replaced
outright names its last writer alone. onetrace tells the two apart by what the next node is given:
exactly the writer's update, or something else. `localize --for` then follows a writer only when a
key it wrote reads differently at the node. The edges are data edges (which node's write a node read), not
the graph's control edges; an approved plan (`declared_edges`) for such a run lists data edges.
LangGraph itself is not imported by onetrace. A state that holds LangChain messages records each message's per-call `id` unless `onetrace.langchain` is imported, and a key whose digest differs on every run reads as a change from its writer every time: import it alongside.

For a value a stage reads by a way onetrace can't see at all (a shared store, a cache),
`@ot.stage(..., reads=["stage"])` records an edge from that stage's latest node in the run, and
`onetrace.reads` names it (`""` where that stage hasn't run yet, as in a loop's first pass; `diff`
and `localize` then say in a `note:` line that no edge from it is recorded). A node that changes the
state it was given in place, without returning the change, is not named as the key's writer: return
every change as an update.

**A gap, not yet fixed:** Python reuses some objects across a program: `None`, `True` and `False`,
and numbers and strings written as literals in your code. A stage that returns one of these, and a
later stage that is given the same value from anywhere else, are linked as if the second had read
the first's output. Return a value that carries the stage's data, not a bare `None`, flag or
constant.

### 16.2 Fields you didn't state

Three fields say what a value means, and the decorators never guess them:

- **`trust=`**, the trust class of the values a stage records (its arguments and its `files=`).
  A stage's own `trust=` applies; otherwise its run's `trust=`. With neither, the values are
  recorded as `externally-sourced`, the most cautious class, and the stage lists `"trust"` in
  `assertions.undeclared`. A stage whose only inputs are earlier stages' return values records no
  value under a trust class, so it lists nothing for it. The run's own arguments (the `intake`
  stage) follow the run's `trust=` the same way.
- **`rederivable=`**, whether the stage's output can be made again from its inputs. Stated on the
  stage (with an optional `note=` saying why) or on `ot.pkg`, it is recorded as stated. Stated on
  neither, the instrument records `rederivable: "false"` with `rederivable_note: "not stated by a
  person"`, and the stage lists `"rederivable"` in `assertions.undeclared`. A `note=` on a stage
  without `rederivable=` is refused when the stage is decorated.
- **`output_trust=`**, the trust class of what the stage returns: `operator-authored` for content
  your code constructed (counts, digests, an index of ids), `externally-sourced` for content that
  arrived from outside (documents, passages, a prompt that quotes them), `model-generated` for a
  model's output. It is separate from `trust=`: a retriever reads your query and returns someone
  else's documents. Unstated, the return value is recorded as `externally-sourced`, and the stage
  lists `"output_trust"` in `assertions.undeclared`. Any other value is refused when the stage is
  decorated. The examples state it on every stage; none of them calls a model, so none shows
  `model-generated`.

The list is written by onetrace, not by your code, so it needs no constant beside it. A stage that
declared no constants of its own carries no `constants` at all:

```json
"assertions": {"undeclared": ["output_trust", "rederivable", "trust"]}
```

A run with undeclared fields is valid and verifies. Nothing is inferred: a field listed in
`undeclared` was not stated by a person, and its recorded value is the cautious default. Add the
meaning when you know it, and the list shrinks.

### 16.3 Which stages a run expects

A decorated run declares its stages up front, as every run does: `"intake"` first when the run
function has parameters, then every `@ot.stage` defined in the run function's module, in the order
they are defined. Pass `@ot.run(stages=[...])` to declare them yourself, for example when the stages
live in several modules.

A stage called during the run that isn't declared is refused at the call. The message names both
fixes: add it to `@ot.run(stages=[...])`, or define the stage in the run's module. Because the
run's arguments are recorded as the `intake` stage, a stage named `"intake"` in the same module as
a run with parameters is refused when it is decorated.

### 16.4 `async def`

Both decorators take `async def` functions, and the decorated function is still a coroutine
function. An async run keeps its record open across every `await`, including in the tasks it
starts with `asyncio.gather` or `asyncio.create_task`: they copy the run with the rest of their
context. Sync and async stages mix freely in one run. The same pipeline written sync and async
records the same nodes, inputs, outputs and edges; only the times, and the order in which
concurrent stages finish, can differ.

### 16.5 A stage called more than once

By default a stage runs once in a run, and its node is the stage's bare name (`retrieve`), as in a
hand-written run. A second call of such a stage is refused with `AmbiguousInstance`, and the message
names both ways to allow it:

- **Declare the stage repeating:** `@ot.stage("refine", ..., repeats=True)`. Every call is
  numbered from the first, `refine#1`, `refine#2`, and so on, even when it runs only once. Loops
  and retries are declared this way.
- **Name each call:** `refine.instance("en")(...)` records that call as `refine#en`. A name given
  this way always wins, in either kind of stage.

A name used twice in one run is refused. So is mixing named and unnamed calls of a stage that runs
once. Calls of one stage that overlap in time (in `asyncio.gather`, or in threads) must each be
named with `.instance()`: numbering them in the order they arrive would not be stable from one run
to the next, so an unnamed overlapping call is refused, even for a repeating stage.

`@ot.run(rederivable=..., note=...)` describe the `intake` stage's instrument, and nothing else.
Left out, the intake records the cautious `"false"` and lists `"rederivable"` in
`assertions.undeclared`. A run function without parameters has no intake, so passing them there is
refused.

### 16.6 Files a stage reads: `files=`

`@ot.stage(..., files=["data/corpus.json"])` digests each named file when the stage starts, before
the function is called, and records it as an input named by its basename (`corpus.json`), with the
stage's trust class. A relative path is read from the working directory at the call.

**This records the file's content when the stage began; it does not prove the function read it.**
If the function changes the file, the record still holds the content it had at the start. Reads
that aren't named in `files=` are not seen.

A missing file is the stage's failure: its receipt records the error, the function isn't called,
and the `FileNotFoundError` reaches you unchanged. Two files with one basename, or a file whose
basename is also a parameter's name, are refused when the stage is decorated, since the two inputs
couldn't be told apart. With `trust="secret"`, nothing is digested and the stage is refused.

### 16.7 When a stage fails

A decorated stage that raises gets a receipt recording the failure exactly as the Recorder API
records it: class `error`, the exception's type as the status, its text as the body, and the
instrument as the origin. The same exception object then reaches your code, unchanged. A stage
that raises `Refusal` records `refused` with its reason and detail, and the call returns `None`. A
return value that can't be encoded fails the stage the same way, with `UnencodableValue`.

The run is still closed and verifies. Each attempt of a retried stage is its own receipt, and all
are kept: declare the stage `repeats=True`, and the failed attempt and the retry are recorded as
`#1` and `#2`.

### 16.8 Switching recording off: `ONETRACE_DISABLE=1`

With `ONETRACE_DISABLE=1` in the environment, `@ot.run` and `@ot.stage` pass every call straight
through: the functions return what they always return, no run folder is created and no file is
written, and none of the refusals that only a recording run makes apply (a second call of a stage,
an undeclared stage, overlapping unnamed calls). `.instance(name)(...)` is a plain call. Nothing
optional is imported because of it.

The variable is read at each call, and only the value `1` switches recording off; unset, empty or
`0`, runs record as usual. Mistakes found when a function is decorated (a lambda as a stage, a run
with no source file and no `manifest=`) are still reported, since they don't depend on recording.

### 16.9 Values of your own types: encoders

Arguments and return values of the types in 16.1 (strings, numbers, booleans, `None`, lists and
dicts of these) are recorded as they are. Two more kinds are recorded without any setup:

- a **dataclass**, as the dict of its fields (a dataclass inside it the same way);
- a **pydantic model**, as `model_dump(mode="json")`. onetrace never imports pydantic itself.

For any other type, register an encoder, a function that turns the value into one of the above:

```python
ot.encoder(Money, lambda m: {"currency": m.currency, "cents": str(m.cents)})
```

An encoder covers subclasses of its type too, unless they have their own, and a registered encoder
wins over the built-in ones. If the encoder raises, or hands back a value of the same type, the
stage stops with `UnencodableValue`, naming the stage, the parameter and the type. A value with no
encoder stops the stage the same way: it is never recorded as `repr()`.

`bytes` passed as an argument are recorded exactly as they are, media type
`application/octet-stream`, the same way a stage's `bytes` return value is stored as `return.bin`.
Bytes inside a list or dict have no JSON form, so they stop the stage; pass them as their own
argument, or register an encoder for the type that holds them.

### 16.10 Choosing the run id: `ONETRACE_RUN_ID`

A decorated run takes its id from `ONETRACE_RUN_ID` when that is set and not empty, and records
`run_id_source: "caller"`; this is how a CI job runs a pipeline and then finds `runs/<id>`.
Otherwise the id is generated, as before. Either way, a `:` in the id is written as `-` in the
folder name only.

The id must be usable as one folder name on Windows and POSIX alike (after `:` becomes `-`): no
`/` or `\`, none of `< > " | ? *`, no control character or line break and no lone surrogate (16.12),
no trailing space or dot, not `.` or `..`, not a name Windows reserves (`CON`, `NUL`, `COM1`, ...),
and at most 255 bytes in UTF-8. Anything else is refused at the call, naming the variable, and
nothing is written.

A run folder that already holds anything is refused at the call, before it is touched: a record is
never merged into or overwritten. That includes a second decorated run in the same process with the
variable still set. Unset the variable or set a new id, or remove the old run. An empty folder is
used as it is. Under `ONETRACE_DISABLE=1` nothing is written, whatever the variable says.

**Its limits:**
- **One id names one run.** A process that calls a decorated run more than once needs a new id for
  each call; with the variable unchanged, the second call is refused.
- **`a:b` and `a-b` name the same folder.** The `:` becomes `-` in the folder name only, so the
  second of the two is refused as a folder that already holds a run.
- **Only `@ot.run` reads it.** A run opened with `Recorder(out_dir, ...)` is written where `out_dir`
  says, whatever the variable holds.

### 16.11 Stages in other threads

A decorated run is found through the calling context, and a thread pool's threads start with an
empty one. So `pool.submit(stage, x)` or `pool.map(stage, xs)` inside a run would find no run and,
as a plain function, record nothing. That is refused instead: a decorated stage called in a thread
with no run, while a decorated run is active anywhere in the process, raises `EmissionRefused`
naming the stage. Carry the run into the thread, with one of these (since 0.4.0):

```python
# one call per item, each named by the item's position (embed#0, embed#1, ...) or by key=
vectors = ot.map(embed, docs, key=lambda d: d.id, workers=8)

# the same for an async def stage, as asyncio tasks
vectors = await ot.gather(aembed, docs, key=lambda d: d.id)

# a pool whose submit carries the run; it names nothing by itself
with ot.pool(workers=8) as pool:
    hit = pool.submit(retrieve.instance("en"), query).result()

# a thread you start yourself
threading.Thread(target=ot.carry(work)).start()
```

`ot.map` and `ot.gather` name each call before any runs: by the item's position in the list you
passed, never the order calls finish, so the same list gives the same nodes in every run. Key by an
id when the list's order isn't fixed: inserting one item at the front of a positional fan-out
changes every node after it, and the comparison says what it sees. A key is a string or an int; two
items with the same key are refused before any call. Results come back in your list's order. A call
that raises is recorded with its error, the others run to the end, and then the first error (in
list order) is raised, with the others named on it. Nothing is lost because a sibling failed.

A carried call belongs to the run it was carried from, even when it runs while another run is
active; one that runs after that run has closed is refused (`run-closed`) and the finished record is
left as it was: join your threads, or leave the pool's `with` block, before the run function returns.

`pool.submit(contextvars.copy_context().run, fn, ...)` still works, and `asyncio.to_thread` copies
the context itself, so it needs nothing. If a call in another thread really belongs to no run, call
the undecorated function, `retrieve.__wrapped__(query)`. With no decorated run active anywhere in the
process, a stage in any thread is a plain function, as outside a run.

**Child processes.** One process writes a run folder. A stage called in a forked child of the run's
process (`multiprocessing` on POSIX, a process pool) is refused by name (`child-process`). A child
started fresh (the `spawn` method, the default on Windows and macOS) carries no run at all, and a
stage there runs unrecorded, as outside any run: do the child's work undecorated and record its
result in a stage of the parent.

### 16.12 Names that become folders

A stage's name and instance name the folder its outputs are staged in, and a decorated run's id
names its run folder. Each must be usable as one folder name on Windows and on POSIX alike,
whichever system records the run, because a run recorded on one is verified and reproduced on the
other. A name that can't be is refused before anything is written, with a `fix:` line naming it:
a stage name when the stage is decorated or the run is opened, an instance when `.instance(name)`
is called or the node starts. Refused: an empty name, `.` and `..`, `/` or `\`, any of
`< > : " | ? *`, a trailing space or dot, a name Windows reserves (`CON`,
`PRN`, `AUX`, `NUL`, `COM1`-`COM9`, `LPT1`-`LPT9`, with or without an extension), and more than
255 bytes. A stage name, an instance and a run id are also refused if they contain a control
character or a line break of any kind (Unicode categories Cc, Cf, Zl and Zp, among them a
right-to-left override or a zero-width space) or a lone surrogate: every name has to print as
itself, in the verifiers' output and the reports. Windows also limits a whole path to 260 characters unless long paths are enabled, which
a name check can't see: keep run folders and names short there.

### 16.13 Linking a query run to its ingest run

Ingest (load, split, embed, index) usually runs once, and query runs read what it built. Say which
recorded ingest run a query run read, on the stages that read it:

```python
@ot.run(corpus=ot.corpus_from("runs/2026-10-01T09-00-00Z-ingest", stages=["retrieve"],
                              index_stage="split"))
def query(question): ...
```

- The first argument is the ingest run's folder, or its chain head (`sha256:` and 64 lower-case
  hex), looked up one level down in the folder that holds your query runs.
- `stages` is required and names stages of this run. A name the run doesn't have, or `"intake"`, is
  refused: when the run is decorated if it states `stages=[...]`, otherwise when it starts, before
  anything is written.
- When the run starts, the ingest run is verified, as `onetrace diff` verifies a run. If it doesn't
  verify, or the chain head isn't found, the query run is refused before anything is written: it
  never links to a record that hasn't been checked.
- `index_stage`, when you give it, names the ingest stage whose output is the chunk index. That
  stage must exist and have one, or the run is refused naming which is missing.
  It is recorded on the linked stages as the constant `corpus_index_stage`, only when given, so a
  change of index stage between two runs shows as a changed setting.
- The link, the ingest run's chain head, is recorded as `assertions.corpus_manifest` on exactly the
  named stages, on every call, and on no other. It needs no constant; a stage whose only assertion
  is the link has no `constants` in its record. A `corpus_manifest` your own code writes with
  `ctx.corpus_manifest` still needs one, and its digest must be in the record's form.

**The link shows which recorded corpus the query run declared it used; it does not prove the
retriever read only that corpus.**

`onetrace localize QUERY_A QUERY_B --doc <document> --runs-root runs/` follows the link one hop
when a query run has no chunk index of its own. It finds the ingest run by its chain head one level
down in `runs/`, verifies it, and takes the chunk index from the ingest stage named as the index.
The hits still come from the query run's own retrieval output, and the view says which run each
part came from. If the ingest run isn't found or doesn't verify, or no index stage is named, the
view reads COULD NOT CHECK and says which.

### 16.14 Settings known only at run time: `ot.constant` and `ot.assertion`

A setting read from a file or an argument can't go in `ot.pkg(config=...)` when the stage is
decorated. Record it from inside the stage instead:

```python
@ot.stage("split", instrument=ot.pkg("splitter", "llama-index-core", kind="transformer"))
def split(docs, settings):
    ot.constant("chunk_size", settings.chunk_size)
    chunks = ...
    ot.assertion("chunk_count", len(chunks))
    return chunks
```

They write the running stage's constants and assertions, numbers and booleans spelled as in
`Instrument.config` (`512` as `"512"`, `False` as `"false"`). An assertion still needs a constant
beside it. Outside a run, and with `ONETRACE_DISABLE=1`, they do nothing. Inside a run but outside
any stage there is nothing to record them on, and they are refused.

**`ot.constant` can be called after a model call.** A stage's constants are written when the stage
returns, so a call anywhere in its body counts, including after the work. Record a setting the
moment you know it, even if only the model's reply tells you (the model version it answered with,
say):

```python
@ot.stage("answer", instrument=llm, output_trust="model-generated")
def answer(prompt):
    reply = client.generate(prompt, temperature=0.2)
    ot.constant("temperature", 0.2)
    ot.constant("model", reply.model)          # known only from the reply
    return reply.text
```

A second call with the same key replaces the first value: the receipt holds the last one. After the
stage has returned, there is no stage to record on, and the call is refused as above.

### 16.15 numpy arrays, LangChain documents, LlamaIndex nodes, and index objects

- **A numpy array** passed to or returned by a stage is recorded as bytes, not as metadata: NumPy's
  own `.npy` form, which carries the dtype, the shape and the order, written from a C-ordered copy,
  media type `application/x-npy`. A returned array is stored as `return.npy`. An array of Python
  objects has no byte form and stops the stage; so does an array inside a list or dict (pass or
  return it on its own). A numpy number inside a value (`np.int64`, `np.float64`, `np.bool_`) is
  recorded as the Python number it holds.
- **LangChain's `Document` and LlamaIndex's nodes** are pydantic models, so they are recorded as
  their JSON dump, with no setup.
- **Index objects** (a FAISS index, a vector-store client) have no encoder, and passing one stops
  the stage. Pass the path of the persisted index instead, and name it in `files=`.

None of these packages is imported by onetrace itself; an encoder is looked up only for a value
whose package you have already imported.

- **LangChain messages** (`AIMessage` and the rest) are pydantic models too, and their dump includes
  `id`, a per-run value (`lc_run--…`): two identical runs then differ at that stage. Register an
  encoder that leaves it out, `ot.encoder(BaseMessage, lambda m: {"type": m.type, "content": m.content,
  "tool_calls": getattr(m, "tool_calls", [])})`; `onetrace doctor` names a recorded output that holds one.

**A tool in your own repository.** `ot.pkg(id, distribution)` reads the version from an installed
distribution. With none installed (code run from its source tree, or vendored), it reads the
`__version__` that the imported module of that name states (since 0.4.0: import it first), and
refuses when there is neither. For code with no version of its own, name the instrument yourself:
`Instrument(id, kind, version, config)` (section 5.2), with the version you pin it by.

### 16.16 Numbers and booleans: rule M for settings, rule V1 for values

A decorated pipeline records numbers and booleans in two places, each with its own rule.

**Rule M: settings and assertions** (`ot.constant`, `ot.assertion`, and an instrument's `config`
when a stage records it: `ot.pkg(config={"top_k": 4})` and `config={"top_k": "4"}` record the same
digest).
A record's constants and assertions are strings, so a value is written as its string:

- a `bool` as `"true"` or `"false"`;
- an `int` as its decimal string (`3` as `"3"`);
- a `float` in RFC 8785's number form, the shortest decimal that reads back as the same double:
  `0.1 + 0.2` as `"0.30000000000000004"`, `1e21` as `"1e+21"`, `-0.0` as `"0"`. Exponent form is
  used outside 10^-6 <= |x| < 10^21;
- NaN and Infinity have no such form, and are refused, naming the key.

No type is recorded beside the value: `0.7` and `"0.7"` give the same digest, as `3` and `"3"` do.
If the difference matters to you, say it in the key or the value.

**Rule V1: arguments and return values** recorded as artifact bytes (16.1). These are stored as
RFC 8785 JSON, media type `application/json`:

- numbers are allowed: floats in rule M's form, integers within +-(2^53 - 1); a larger integer
  stops the stage with `UnencodableValue`, whose fix is to record it as a string;
- booleans are JSON `true` and `false`;
- keys are sorted and there is no whitespace.

**The two encodings, named apart:**

- **`ctx.write_json`: the SDK's canonical form, no numbers.** The Recorder API's own form is
  unchanged: it refuses a number, so a value you write yourself is always a string you chose.
- **Decorated values: RFC 8785, numbers allowed.** Only what the decorators store for you
  (arguments and return values) uses it.

Neither changes the record's format: a receipt records an output's name, digest and media type,
not how its bytes were encoded.

### 16.17 `@ot.run`'s defaults

Everything `@ot.run` doesn't take from its arguments, it takes from these defaults:

| Option | Default |
|---|---|
| `policy` | `"fail-closed"` (5.8) |
| `manifest` | the source file of the module that defines the run function. With no source file (a REPL, a notebook cell) `@ot.run` is refused when it decorates, with `fix: pass manifest=<path to your pipeline file>` |
| topology | always on for a decorated run: its manifest carries `edges`, since a decorated pipeline may fan out, fan in or overlap, which a run in declared order can't record |
| `stages` | optional. Left out: `"intake"` (when the run function has parameters), then every `@ot.stage` name defined in the run function's module, in definition order, each once (16.3) |
| the intake stage | `"intake"`, only when the run function has parameters: each argument is recorded as an input named by its parameter, in rule V1's encoding (16.16), with the run's `trust=` (16.2). A stage of your own named `"intake"` in that module is refused |
| the return value | not recorded on its own: what a run returns is a stage's return value, recorded by that stage (16.1) |
| `run_id` | generated, recorded with `run_id_source: "generated"`; `ONETRACE_RUN_ID` gives your own (16.10) |
| `run_dir` | `"runs/{run_id}"`, with a `:` in the id written as `-` in the folder name only; the recorded `run_id` keeps its `:` |
| `sign_with` | none: the run isn't signed. A key file's path, or `onetrace.env("NAME")`, signs the run at close (17.2) |
| everything else | the `Recorder`'s own defaults (5.1) |

### 16.18 What a run says when it closes: `ONETRACE_QUIET=1`

When a decorated run closes, `@ot.run` writes two lines to stderr: the folder the run was written to,
and the `onetrace-verify` command that verifies it.

```
onetrace: run written to runs/demo
next: onetrace-verify --require-artifacts runs/demo
```

They are written once per run, after the run's record is complete, also when a stage raised and the
run ends in an error. A folder holding a space, or a character a shell would read, is shown in double
quotes, so the command can be pasted as it is; the folder is shown with `/` on every system, which PowerShell,
cmd.exe and sh all accept. stdout is never written to.

Only a decorated run (`@ot.run`) says this. A `Recorder` you open and close yourself (section 5)
writes nothing to stderr when it closes.

When nothing was recorded inside the run (its stages ran in threads or tasks that don't carry the
run's context, 16.11), there is no record, and the first line says so instead:
`onetrace: no run written to runs/demo: no stage was recorded inside the run`, with how to call the
stages inside it.

`ONETRACE_QUIET=1` in the environment suppresses the two lines; only the value `1` does. With
`ONETRACE_DISABLE=1` (16.8) no run is opened, so nothing is written.

The same setting also silences `onetrace-verify`'s summary line and its `fix` lines, which it writes to stderr (section 8.1). Its rows and verdict on stdout, its exit code and `--json` don't change.

### 16.19 Keeping a stage's text inputs: `keep_inputs`

A stage's inputs are recorded as digests, never as text. To read what a stage was given, keep the text of named inputs beside their digests:

```python
@ot.stage("answer", instrument=llm, keep_inputs=["question"])
def answer(question, passages):
    ...
```

**A stage with `keep_inputs` stores that input's text in plain form in `inputs/`. Keep inputs only when you would also keep them in a log. `trust="secret"` inputs are never kept.** It is off unless you name an input, and a person decides it, as for `trust=`.

- **What is kept.** Each named input whose value is a `str`, stored in `inputs/<receipt stem>/<name>.json` as exactly the bytes its digest was computed over: for a decorated stage, the text as a JSON string. A hook keeps its request the same way, as the bytes its digest is over: the call's parameters as canonical JSON (onetrace-auto with `ONETRACE_AUTO_KEEP` including `inputs`; the Hermes plugin's `request`, `arguments` and `goal`). The file's SHA-256 is the input's digest, and the receipt is unchanged: the same input entry, the same digest. `inputs/` is beside `artifacts/`, never inside it. `@ot.run(keep_inputs=[...])` does the same for the run's own arguments.
- **What is not kept, and the stage goes on:** a value that is not text, recorded as before and listed as `not text (<type>)`; an input whose stored bytes are over the cap, listed as `over <cap> bytes`; an input not passed, `no value passed`; an earlier stage's output passed on whole, which is a link to that stage, `an earlier stage's output`. A stage that doesn't finish keeps nothing: its files are removed, and its inputs are listed as `the stage did not finish (<outcome>)`.
- **The cap is on the stored bytes,** the JSON string as written to the file, so the cap and the file's size are the same number: `keep_inputs_cap=`, 4096 by default, at most 65536. A name that is not a parameter of the function, or a cap out of range, is refused when the stage is decorated.
- **The record says what was kept,** in two constants only onetrace writes: `onetrace.kept_inputs` lists the kept inputs, and `onetrace.inputs_not_kept` each named input that wasn't, with why. A constant of your own whose name starts with `onetrace.` is refused, whether set with `ctx.constant` or straight into `ctx.constants`; it is read once, as 0.3.0 read it (falsy as no constants, anything else as `dict()` reads it), and a name that is a `str` subclass (a `StrEnum` member, say) is read as its characters, as 0.3.0 recorded it. This guards against mistakes through the public interface: a stage's code runs in the recorder's own process and could still write anything there, so a record is only as trustworthy as the code that ran beside it. Kept text counts towards `max_run_bytes`.
- **A reader shows the text only when the record lists the input as kept and the file's SHA-256 equals its digest,** read by its form: a JSON string is that string, other UTF-8 is that text (a hook's request, so a body that is itself a JSON string shows unquoted), and bytes that are not text read `kept as bytes, not text; not shown`. A runner's `{input:request}` on a hook's step is refused: a hook's request is the call's parameters, not one value. `onetrace diff --text` shows a changed kept input as `- "<baseline>"` and `+ "<candidate>"` under its line, each escaped one character for one character as the verifier escapes names. Otherwise it reads `not kept`, `not kept: file missing`, `text does not match its digest; not shown`, or `kept as bytes, not text; not shown`. A file under `inputs/` that the record does not list is never shown.
- **Checking it.** `onetrace-verify` (0.2.0 and 0.2.1) does not read `inputs/`: its result is the same with or without the files. The SDK's own check (`python -m onetrace.sdk_verify`) adds a row per kept input, `kept input text matches its digest`: PASS, FAIL, or NOT RUN when the file was removed; and a note, `inputs/: unlisted file`, for a file no receipt lists.
- **Removing the text** (all of `inputs/`, or one file) is allowed and leaves the run verifiable: the digests are in the receipts.

### 16.20 The model-call record: `onetrace[model-call]`

`onetrace.model_call` writes one canonical **model-call record** per model call, as an ordinary output of the stage that made it. It never changes the receipt format and never changes the reading of a run's receipts; its own verifier rows read as every other row does, and a FAIL on one fails the run like any other FAIL. A run that writes no record is byte-for-byte the run it would be without the feature. Installed with `onetrace[model-call]`; the vLLM and transformers adapters import the engine only when used, so the engine stays your own version.

```python
import onetrace.model_call as mc
from onetrace.model_call import hosted, record

def answer(ctx, question):
    rec, status = hosted.call(transport, endpoint, request, key, ctx=ctx)   # writes model_call.json
    return mc.load(rec)
```

Every field that describes the call is a value object in one of five states — `observed`, `declared, not observed`, `declared, contradicted`, `not observed`, `not applicable` — with its source; a field the writer cannot fill is `not observed` or `not applicable`, never left out. The first record a stage writes is `model_call.json`, then `model_call.2.json` and so on. A per-step capture, when taken, is a separate `model-generated` output (`model_call.<n>.steps.json`) the record names by digest; the record holds no token id or text at any level. `mc.compare(a, b)` returns `same`, `diverged` or `could not compare`, and nothing else. `ot.model_from(run, stages=[...], serve_stage=...)` passed as `@ot.run(model=...)` records a verified model link in the corpus-link form. A verifier gains record rows for a run that holds a record, reading as its receipt rows do. The record, its states and sources, the capture levels, the comparator's results, the verifier's rows and what the record does not claim are specified in [the model-call record](model-call-record.md), with its schema `docs/model_call_record.schema.json` (`model-call-record/1.0`).

### 16.21 Keeping a step's configuration: `keep_config` (0.7)

```python
@ot.stage("answer", instrument=llm, keep_config=True, keep_config_except=["api_key"])
def answer(question): ...

@ot.run(stages=["retrieve", "answer"], keep_config=True)   # every step's, unless a stage says otherwise
def pipeline(question): ...
```

**`keep_config=True` keeps the step's instrument configuration as a file of the run.** It is off unless you set it. It is accepted on `@ot.stage`, `@ot.run`, `Recorder` and `Recorder.stage`.
- **What is kept.** The configuration, in canonical form, as `config/<receipt stem>/config.json`, beside `artifacts/`. The receipt's `config_kept` names it: `name`, `digest` and `bytes`. The digest equals `instrument.config_digest`.
- **Keys left out.** A key named in `keep_config_except=[...]` is written as `not kept`, and `config_kept.partial` is `"true"`; the digest is then the kept bytes' digest, and the verifier reads the equality NOT-RUN, `configuration kept in part`, never FAIL. A kept configuration is a file of the run, so it can hold a path or a host you did not mean to share: leave such keys out.
- **Which wins.** A stage's own `keep_config=` wins over the run's; the keys left out are both's. The intake and close receipts, and a step recorded by a hook, never carry it.
- A value that is not `True` or `False`, or an `except` list that is not a list of keys, is refused where it is declared, with the code [`keep-config`](errors.md#keep-config).
- `onetrace reproduce --config-of` (section 10.3) and a runner's `config.<key>` params read the kept file. onetrace-verify 0.6.1 does not read `config_kept`.

### 16.22 Step expectations: `ot.expect.*` (0.7)

```python
@ot.stage("calibrate", instrument=cal, expect=[
    ot.expect.range("value", lo="0", hi="500", unit="kPa"),
    ot.expect.relation("value", "difference", of=("raw", "offset"), within="0.01"),
    ot.expect.member("value"),
])
def calibrate(reading): ...
```

**An expectation is a rule a step declares about its own output.** The verifier reads it on every run, with no other run to compare against. `expect=[...]` is accepted on `@ot.stage` and `Recorder.stage`, and each receipt of the step carries the list in `expectations`, `declared` `with the run`, with each declaration's digest. The run's data is never put in a declaration.

**The four kinds.** Every bound is a decimal string, as `"0"`, `"-1.5"` or `"0.01"`:
- `range(target, lo=, hi=, unit=)`: the value is at least `lo` and at most `hi`; either may be left out, not both. `unit` labels the bounds and is not read: use `unit(...)` to check a unit.
- `unit(target, unit)`: the value at `target` is the string `unit`.
- `relation(target, op, of=(a, b), within=)`: the value is within `within` of `a - b` (`difference`), `a + b` (`sum`) or `a / b` (`ratio`), `a` and `b` being two values of the same output.
- `member(target)`: the output holds a value at `target`.

A target is a member of the return value (`"value"`), a JSON Pointer into it (`"/a/0/b"`), or an output by name and a pointer into it (`"out.json#/n"`). An expectation's row is `expect <step>.<name>`; unnamed, it is `<target> <kind>`. A bound that is not a decimal string, a kind outside the four, or a name repeated in one step is refused where it is declared, with the code [`expectation`](errors.md#expectation).

**How each reads.** One row per expectation: PASS, FAIL naming the value and the rule, or NOT-RUN.
- Any kind reads NOT-RUN where the output was not kept or is not readable as JSON.
- A value is read as a decimal from its JSON text, never through a float: a JSON number as written, or a decimal string. `true` and `false` are not decimals.
- `range` reads NOT-RUN where the target names no value or the value is not a decimal.
- `unit` compares the value as a string, and reads NOT-RUN where the target names no value.
- `relation` reads NOT-RUN where the target or either of its two values names no value or is not a decimal. It is computed to 100 significant digits, and a ratio over zero FAILs.
- `member` FAILs where the target names no value.

**Expectations written after the run.** `onetrace expect write SOURCE --out FILE` writes an `onetrace-expectations/1` file from a JSON array of entries, each with `step` (the step's node id, as `calibrate` or `fetch#2`), `kind`, `target`, an optional `name`, and the kind's own members (`of` as a two-item array). Each entry is `declared` `after the run`, the file is sealed (not signed), and a file already there is never overwritten. The run's receipts are never edited. `onetrace-verify --expectations FILE RUN` reads it:
- the row `expectations file` FAILs where the file's seal does not recompute over its content, and no entry is then read;
- each entry's row is `expect <step>.<name> (declared after the run, <seal>)`, read as above. It FAILs where the run records no such step, and where an earlier entry of the file has the same `name` for the same `step`: the first is read, and each later one FAILs. `onetrace expect write` refuses such a source.

An expectation declared after the run says nothing about what was expected when the run was made. onetrace-verify 0.6.1 does not read `expectations`, and does not take `--expectations`.

**What it shows.** An expectation that holds shows the declared rule held, not that the output was right.

## 17. Signing a run

A signature is an Ed25519 signature over a finished run's chain head, by a key you hold. It is stored as its own file, `signatures/<n>.json`, beside the run's receipts. Like an anchor, it is never part of the chain: signing changes no byte that was there before, so the chain head stays byte-identical, and a run may carry several signatures (a recorder and a reviewer, say). Signing and anchoring work together in either order.

**A signature does not show:**
- that the key wasn't stolen or misused;
- that the run's output is correct;
- when the record was signed (that is an anchor's job);
- who the person behind the key is. The verifier knows keys, not people; your trust list is how you connect a key to a name.

What it does show: the holder of that private key signed this exact record.

### 17.1 Making a key

On macOS or Linux:

```
mkdir -p ~/keys
onetrace keygen --out ~/keys/recorder.key
```

On Windows, in PowerShell:

```
New-Item -ItemType Directory -Force "$HOME\keys"
onetrace keygen --out "$HOME\keys\recorder.key"
```

On Windows, a folder in your user profile (`$HOME`, which is `C:\Users\<you>`) is private to you by default: other standard users on the machine can't read it, but administrators can. Step 8 of [Get started](https://oneproof.dev/get-started.html) makes a key and signs a run, start to finish.

`onetrace keygen` writes a new private key as PEM, with owner-only permissions (0600) on Linux and macOS, and prints the public key, its `key_id` (the `sha256:` fingerprint of the public key's 32 raw bytes) and where the private key was written; it never prints the private key. It never overwrites a file, and it refuses a path inside a run folder. It doesn't create folders, so make the key's folder first, as above: a path whose folder is missing is refused, and nothing is written. On Windows it can't set owner-only permissions itself: the file inherits its folder's access list, and `keygen` says so. Keep the key in a folder only you can read.

`--test-only` adds a first line saying the key was made for tests. A test key is made for one test and never reused.

### 17.2 Signing

- **At close:** `Recorder(..., sign_with="~/keys/recorder.key")`, or `sign_with=onetrace.env("ONETRACE_SIGNING_KEY")` for a key held in an environment variable as PEM text. `@ot.run(sign_with=...)` passes it to its recorder. A key path may start with `~`. The key is checked before the run writes anything; the run is signed after its manifest is written and verified, once.
  - A run that recorded nothing writes no manifest, so there is nothing to sign: `close()` returns as it would without `sign_with`.
  - If signing fails at close (the key file was removed since the run started, say), `close()` raises `SignRefused`: the manifest stands, the run is unsigned, and the run folder is released. Sign it afterwards with `onetrace sign`. If the signature was stored but couldn't be confirmed, `close()` raises `SignNotConfirmed`, and a second `close()` doesn't sign again. Under `@ot.run` either exception comes out of the decorated call.
  - A signature says who signed the record, not that it verified: under `fail-open`, a run the verifier refused is still signed. Check it with `onetrace-verify`.
- **Afterwards:** `onetrace sign RUN --key PATH` or `onetrace sign RUN --key-env NAME`, with an optional `--signer "label"`. It exits 0 when the signature is stored and confirmed, 1 when it is refused (nothing stored), and 3 when it was stored but could not be confirmed as landed in this run.
- **Only a closed run is signed by default.** A run whose chain does not end with its close receipt (it was killed, or it was written before format 0.4) is refused, with a `fix:` line naming `--not-closed`: nothing in its record says it finished, and a signature over it would read as a signature of a finished run. `onetrace sign RUN --key PATH --not-closed` (or `sign_run(run, key, not_closed=True)`) signs it anyway, and the record says so inside the signed bytes: format `stage-receipt-signature/0.2`, with `closed: "false"`, over `stage-receipt-signature/0.2:not-closed:` followed by the chain head. `--not-closed` on a closed run is refused. onetrace-verify 0.6.1 does not read the 0.2 record: it FAILs it, naming the member `closed`, the stricter reading. A later onetrace-verify reads it as signed and not closed.

**Key custody.** The key is never written into a run folder, never logged and never printed. A key file inside the run folder is refused before it is read, whether it is really there, reached through a link inside the folder, or a hard link to it anywhere under the folder (the refusal names that file, never the key). A key path must be a regular file of at most 64 KiB. In CI, keep the key in the CI secret store and pass it as an environment variable with `--key-env` or `onetrace.env(...)`.

**A key onetrace never holds.** A `onetrace.signing.Signer`, given where a key goes (`sign_with=`, `sign_run(run, signer_object)`), signs through its own sign call: a key service's key (Azure Key Vault, AWS KMS) or an HSM's, by `alg` `ecdsa-p256-sha256`, `ecdsa-p384-sha384`, `rsa-pss-sha256` or `ed25519`. The record is the same `stage-receipt-signature/0.1`, and its `signer` names the key version that signed, as `<service> <id>`. Before anything is written, onetrace checks the signature against the public key the signer gave, with onetrace-verify's own check; a signature that doesn't verify, a label beside a key reference, or a reference over 200 characters is refused, and nothing is stored. An error names the service and the key, and the error's type, never what the service answered. `design/signing_keys.md` describes each service.

**Azure Key Vault:** `AzureKeyVault("https://<vault>.vault.azure.net/keys/<name>[/<version>]", credential)` from `onetrace.signer_azure`, with the `[azure]` extra (`pip install --require-hashes -r requirements-crypto.txt -r requirements-azure.txt`). The credential is an `azure.identity` `ManagedIdentityCredential` or `WorkloadIdentityCredential`, nothing else; signing is refused while `AZURE_CLIENT_SECRET` or another secret variable is set. The key is an EC P-256 or P-384 key, or RSA of at least 3072 bits. The vault is sent the message's digest, never the message, and the record's `signer` is `azure-key-vault <kid>`, the version that signed. Tested against a fake of the Azure SDK's transport only; a real key is the deploy test's.

**AWS KMS:** `AwsKms("<key id, ARN or alias>")` from `onetrace.signer_aws`, with the `[aws]` extra (boto3, the `[s3]` extra's pins, `requirements-s3.txt`). The session's credentials must be an IAM role's (an instance or task role, EKS Pod Identity, or a web identity such as GitHub Actions' OIDC token); signing is refused while `AWS_ACCESS_KEY_ID` or `AWS_SECRET_ACCESS_KEY` is set, or where the credentials come from a static key. The key spec is `ECC_NIST_P256`, `ECC_NIST_P384`, `RSA_3072` or `RSA_4096`. KMS is sent the digest, never the message, and the record's `signer` is `aws-kms <ARN>`, the ARN KMS answers, never an alias. Tested against botocore's Stubber only; a real key is the deploy test's.

**A hardware security module, through PKCS#11:** `Pkcs11Key(module, token_label, key_label, pin=onetrace.env("NAME"))` from `onetrace.signer_pkcs11`, with the `[pkcs11]` extra (`pip install --require-hashes -r requirements-crypto.txt -r requirements-pkcs11.txt`). `module` is the HSM vendor's PKCS#11 library; the PIN is the name of an environment variable holding it, never a value. EC P-256 and P-384 keys and RSA of at least 3072 bits; the token signs the digest onetrace computes, and the record's `signer` is `pkcs11 <token>/<key label>/<CKA_ID in hex>`. Tested against a real token in CI only, Ubuntu's `softhsm2` package (the key-services job), and everywhere against a fake of python-pkcs11 that refuses a key object once its session is closed; no SoftHSM runs on the build machine.

`--signer` (or `signer=`) is a label the signer claims, such as "nightly CI". It is stored as a claim and only ever reported as claimed: the name the verifier shows as the signer comes from your trust list, never from the record.

Signatures are stored the way anchors are (section 15): names are allocated without overwriting, the record is linked in from beside `signatures/`, and it is reported stored only when it is confirmed in this run's folder. **Sign a run folder that nobody else is writing to.**

### 17.3 Checking signatures: `onetrace-verify RUN --trust FILE`

The trust file lists the keys you trust, each with your label for it:

```json
{"format": "onetrace-trust/0.1", "keys": [{"key_id": "sha256:<64 hex>", "label": "ci-key"}]}
```

Each file in `signatures/` gets one row, after the anchors' rows:

| Signature | Row |
|---|---|
| Valid, and the key is on your trust list | **PASS**: "signed by ci-key (sha256:…)" |
| Valid, but the key is not on your trust list (or no `--trust` was given) | **SIGNED-UNTRUSTED**: "signed by an untrusted key sha256:… -- signer not on the reader's trust list". Never a pass. |
| An `alg` this verifier doesn't implement | **NOT-RUN**, naming the algorithm |
| Without `onetrace-verify[crypto]` | **NOT-RUN**: "install onetrace-verify[crypto] to check signatures" |
| Invalid, or for another run's chain head, or malformed | **FAIL** |

A FAIL makes the verifier's result FAIL (exit 1). SIGNED-UNTRUSTED and NOT-RUN leave the result as it would be without the signature. After the summary, each count has its own line. An untrusted signature reads "records beside the chain: 1 signed by an untrusted key -- signed, and the signature is valid, but by a key not in your trust file: it shows the record is unchanged since signing, not who signed it. It leaves the result as it would be without it." `--json` gives the counts as `summary.records_signed_untrusted` and `summary.records_not_run`, each with its note. For a signed run, the text output also prints what a signature does not show, and `--json` carries the same four statements as `"non_claims"`. A run with no signature reads exactly as before. The command a run prints when it closes (`next: onetrace-verify --require-artifacts …`, section 16.18) has no `--trust`, since a run can't know its reader's trust file: add `--trust FILE` to see a trusted signature as PASS.

**The key version that signed: `--key-set FILE`.** A signature made through a key service (section 17.2) names the key version that signed in `signer`, as `<service> <id>`. Given the key's public keys as a key set, `{"format": "onetrace-key-set/0.1", "keys": [{"service", "id", "alg", "public_key"}]}`, which the key's owner exports from the service once per version, the signature row adds `key version <id> verified against the key set` where the set names that version with the record's public key, and `key version <id> claimed, not checked` where no set is given or it doesn't name the version. A set that names the version with another public key is FAIL. The version is reported beside the row's own outcome, never in place of it: the trust file still decides PASS or SIGNED-UNTRUSTED. After a key rotates, a run signed under the old version still verifies: keep the old version in the key set and its `key_id` in the trust file. The verifier never calls the service.

**The order of the checks is fixed.** The file's size and nesting caps, the record's structure and its binding to this run's chain head come first, with or without the extra and whatever the algorithm; a failure there is FAIL. Only then may a row read NOT-RUN. A malformed record, or one for another run, is never shown as NOT-RUN.

**The record:** `format`, `"stage-receipt-signature/0.1"`; `chain_head`; `alg`, `"ed25519"`, or one of the three a key service signs with, `"ecdsa-p256-sha256"`, `"ecdsa-p384-sha384"` and `"rsa-pss-sha256"` (an RSA key of at least 3072 bits); `public_key`, for Ed25519 64 lowercase hex, for the others the key's SubjectPublicKeyInfo in lowercase hex; `key_id`, which must be the sha256 of those bytes; `signature`, base64 of the 64-byte signature over `stage-receipt-signature/0.1:` followed by the chain head; and optionally `signer`, the claimed label. A record written as `onetrace-signature/0.1`, the name before 0.2.0, is FAIL: a development build before 0.2.0 wrote it, and it can't be made valid. The fix is to move it out of `signatures/` and sign the run again with `onetrace sign`, which writes the new one.

**onetrace's own strictness.** The approved −01 text leaves these open:
- a member the record format doesn't define is FAIL, and the row names it;
- a file in `signatures/` that isn't named `<n>.json` is FAIL;
- a `signatures/` that is a link is FAIL, and nothing in it is read.

`diff` and `localize` never change a verdict for a signature. A signed run's report carries its rows under `"signing"`, as the verifier reads them with no trust list, so a valid signature shows as SIGNED-UNTRUSTED there.

### 17.4 Recording a decision about a run: `onetrace decide`

A **decision record** is a person's or a service's signed statement about a closed run: "this run is accepted", "this
step's output is rejected", with a reason. It is written beside the chain as the run's next `decisions/<n>.json`,
format `onetrace-decision/0.1`, and changes no receipt, the manifest or the chain head. It is not the decision a step
cites while it runs (onedoor's, in the receipt's `authorization`, read with `--decisions`): that one is a member of a
receipt; this one is a file in `decisions/`.

```sh
onetrace decide RUN --verdict accepted --key decider.key --decided-by console-user-4711 --reason "checked by hand"
onetrace decide RUN --verdict rejected --step receipts/03-answer.json --key decider.key --decided-by console-user-4711 --reason "the answer cites a withdrawn source"
onetrace decide RUN --verdict reversed --reverses 1 --key board.key --decided-by console-user-0042 --reason "accepted too early"
```

From Python: `onetrace.decision_record.decide(run_dir, "accepted", key=..., decided_by=..., reason=...)`.

- **The verdict:** `accepted`, `rejected` or `reversed`. A decision is about the run, or about one step, named by its
  receipt's file (`--step`); the record holds that file's digest too, so it can't be read as being about another step.
- **A reversal is a new record, never an edit.** `--reverses N` names the record it reverses (its digest is written),
  and the reversal takes that record's subject. A reversal names the record it reverses and ends it; reversing a
  reversal does not bring the earlier decision back. To accept the run again, record a new accept. Nothing is removed:
  each record names the one before it, so `decisions/` is a chain of its own. A reversal must be signed by a key that
  may give `reversed` (below): having signed the decision it reverses is not enough.
- **The reason:** at most 2,000 characters, or, for a reason kept elsewhere, `--reason-digest sha256:<hex>`, its
  digest; its file is not in the run.
- **Who decided, `--decided-by ID`:** an id the deciding service maps, not an email address or a name. onetrace records
  it as given and never checks it: it is the signer's word.
- **The key:** an Ed25519 key file (`--key`, or `--key-env NAME`), as `onetrace sign` takes one, or from Python a key
  service's key (section 17.2's signers). The record is checked as the verifier reads one before it is stored; a
  decision about a run that isn't closed is refused.

**Which keys may decide: `onetrace-verify RUN --deciders FILE`.** A signature shows which key signed, not who may
decide. The deciders file, given as `--deciders FILE`, says which key may give which verdict,
`onetrace-decider-trust/0.1`, kept apart from `--trust`: a key trusted to sign a run is not, by that, trusted to accept it.

```json
{"format": "onetrace-decider-trust/0.1", "deciders": [
  {"key_id": "sha256:<64 hex>", "label": "release board", "verdicts": ["accepted", "rejected", "reversed"]},
  {"key_id": "sha256:<64 hex>", "label": "reviewer", "verdicts": ["accepted", "rejected"]}]}
```

onetrace-verify reads `decisions/` whenever it is there, with or without the option. Each record gets its rows, in this
order:

| Row | PASS | FAIL |
|---|---|---|
| `decisions/<n>.json: form` | every member of its type, and no other | a member missing, unknown or of the wrong type; a file that isn't `<n>.json` |
| `decisions/<n>.json: bound to this run` | its run and chain head are the manifest's | either differs |
| `decisions/<n>.json: the folder's chain` | `prev` names the record before it (`-` for `1.json`) | it doesn't; a number skipped |
| `decisions/<n>.json: subject` | the run, or a receipt of this run with that digest | another receipt, or one not in the chain |
| `decisions/<n>.json: reverses` | (a reversal) an earlier record about the same subject | no such record, a later one, or another subject |
| `decisions/<n>.json: signature` | valid, by a key the deciders file lets give this verdict | invalid; or a key on the file that may not give it |

A valid signature by a key not on the deciders file, or with no `--deciders`, reads **SIGNED-UNTRUSTED**; an `alg` the
verifier doesn't check, or no `[crypto]` extra, **NOT-RUN**. Neither is a pass. A FAIL makes the run's result FAIL; a
sound record that rejects is not a FAIL of the run. After the verdict, one line per subject names the decision in
force: the last record about it whose every row reads PASS, and how many came before it, as `decisions: in force --
the run: accepted (decisions/1.json, 0 before)`; `--json` gives the same as `decisions_in_force`. With no `--deciders`
no record reads PASS, so none is in force, and the line says so.

**`--require-accepted`** makes a run exit 1 unless a decision accepting the run is in force, signed by a key the
deciders file lets accept, with its own row, `accepted required`. A run accepted and then reversed fails it.

**What a decision record does not show:** that decided_by is who decided: it is the signer's word; that decided_at is
when: it is the deciding service's clock; that the reason is true; that a decision was ever shown to anyone; that no
record was removed from the end of decisions/. The verifier prints these after the verdict, and `--json` carries them
in `"non_claims"`. Each record names the one before it, so a record removed from the middle breaks the chain; no anchor
covers `decisions/`, so one removed from the end is not shown.

**Older readers.** onetrace-verify 0.10 and earlier don't read `decisions/`: a decision recorded there, or its reversal,
is not shown by them. They read a run holding it as the same run without it, a broken record included; it never turns
their FAIL into a PASS.

## 18. Seeing a run in your tracing tool

**A trace is a view of a record, never evidence.** Collectors drop, sample, rewrite and re-time
spans. Whether two runs agree, or whether a run is intact, is answered by `onetrace-verify` and the
comparison verbs reading the record, never by a trace. Nothing in onetrace reads a trace back.

```sh
onetrace export otel runs/<run id> --out trace.json
```

writes the run as one OpenTelemetry trace in OTLP/JSON. It makes no network calls and needs no
OpenTelemetry package. Sending the file to your collector is your step, with the collector's own
file receiver. `--service-name NAME` sets the resource's `service.name` (default `onetrace`). A run
that can't be read is refused (exit 2) and nothing is written.

What it writes:

| onetrace | the trace |
|---|---|
| the run | one trace, a root span `onetrace.run` from the first stage's start to the last stage's end |
| trace id | the first 16 bytes of the chain head |
| a receipt | a span `onetrace.stage <node>`, a child of the root; its id is the first 8 bytes of the receipt file's sha256 |
| a `receipt:` input | a span link, `onetrace.edge = "receipt"`; with `link_parts=True`, one per linked parameter, with `onetrace.param` and the pointer's depth and digest (`onetrace.pointer.depth`, `onetrace.pointer.digest`), never the pointer: its keys are part of the output (a digest can confirm a key someone guesses) |
| a held step's attempted link | a span link, `onetrace.edge = "attempted"` |
| outcome ok | status Unset |
| outcome error | status Error, `error: <exception type> (origin <origin>)`; the exception's text is not exported |
| outcome refused | status Error, `refused: <reason>`; the root span is Error too |
| the run id, chain head, coverage, anchor state, `outputs_kept` | attributes on the root span (`onetrace.run_id`, `onetrace.chain_head`, `onetrace.coverage.*`, `onetrace.anchor.state`, `onetrace.outputs_kept`), with `onetrace.note`: a view of the record, never evidence |
| the SDK and the record's format | the resource's `onetrace.sdk.version` and `onetrace.format`; the scope's `name` and `version` |

A stage span also carries its stage and node, `onetrace.outcome`, its start and end from the
receipt's `time`, its receipt digest, its instrument's name, version and
digest, the counts and digests of its inputs and outputs (at most 64 digests each; when cut,
`onetrace.inputs.digests_cut = "true"`), its output bytes, and a count per trust class.

**Never exported:** input, output, constant or assertion values (a part link's pointer included), an
exception's text, file paths. Names are exported: a stage's, a node's, a parameter's. A key you give
`ot.map` becomes part of a node's name, so choose one that isn't a value you wouldn't send.

**The export doesn't verify.** A run onetrace-verify fails still exports, and nothing in the trace
says so. Verify the run first.
A trace backend is a wider audience than the run folder. To put a value on a span, add it with your
own tracer.

The same run always exports to the same bytes. A changed receipt changes its own span's id and the
id of every span after it, since each later receipt's `prev` link changes with it.

### 18.1 Sending a run to a backend

The file `onetrace export otel` writes is what an OpenTelemetry Collector's file receiver reads, as written: one OTLP
JSON request (an `ExportTraceServiceRequest`, here `{"resourceSpans": [...]}`) per line, in OTLP's JSON encoding. The
export writes one such request, on one line, ending in a newline. No conversion is needed. This was read from the
receiver's own README and source (`otlp_json_file`, in otelcol-contrib v0.164.0), which reads each line of a file as one
request.

**Sending is your step.** onetrace makes no network calls: the Collector reads the file and sends it, with the
destination's key read from your environment. The trace it sends is a view of the record, never evidence (above), and
it holds no input, output, constant or assertion value, no exception's text and no file path. For continuous sending
from a runs folder, use the console's forwarding, from console 0.9.

The Collector's configuration, in full, here for LangSmith (the other destinations below change only the exporter):

```yaml
receivers:
  otlp_json_file:
    include:
      - ./traces/*.json
    start_at: beginning
    max_log_size: 64MiB
exporters:
  otlp_http:
    endpoint: https://api.smith.langchain.com/otel
    headers:
      x-api-key: ${env:LANGSMITH_API_KEY}
      Langsmith-Project: ${env:LANGSMITH_PROJECT}
service:
  pipelines:
    traces:
      receivers:
        - otlp_json_file
      exporters:
        - otlp_http
```

Then, with the key in your environment and the exported files in `./traces/`:

```sh
onetrace export otel runs/<run id> --out traces/<run id>.json
otelcol-contrib --config collector.yaml
```

- **The key is read from the environment** (`${env:LANGSMITH_API_KEY}`), never written in the file.
- **`start_at: beginning`** reads the files already there. The receiver's default, `end`, reads only what is added to
  a file after the Collector starts, so an exported file would not be sent.
- **`max_log_size`** must be larger than your largest exported file. The receiver's default is 1 MiB, and a longer line
  is split, which the receiver can't read as a request.
- **The Collector keeps running and watches the folder:** a file added is read, and a file changed is read again in
  full, so its spans are sent again. Stop it once the spans have arrived.
- **A restarted Collector sends every file again.** The receiver keeps how far it has read each file in memory only, so
  started again with `start_at: beginning` it reads every file in `./traces/` from the start, and the destination gets
  their spans a second time. The receiver's `storage` setting, naming a storage extension, keeps those offsets across a
  restart (the receiver's README); this recipe does not use it. Without it, move the files already sent out of the
  folder before starting the Collector again.
- **The names are the Collector's own,** as v0.164.0 has them: the receiver `otlp_json_file` and the exporter
  `otlp_http`. Older configurations name them `otlpjsonfile` and `otlphttp`, which v0.164.0 still accepts as
  deprecated names.
- `otlp_http`'s `endpoint` is a base address: the exporter adds `/v1/traces` itself. A full address goes in
  `traces_endpoint`, which is used as given.

**Destinations.** Each was read from its own documentation on 2026-11-15; check the page before you rely on it.

- **LangSmith** (https://docs.langchain.com/langsmith/trace-with-opentelemetry): the endpoint
  `https://api.smith.langchain.com/otel` (a self-hosted LangSmith: its API address and `/otel`) and the header
  `x-api-key`, as above. The page says that `/otel/v1/traces` as the base endpoint returns 404. In a project-based
  workspace, `Langsmith-Project` names the project. In an agent-based workspace, send `Langsmith-Agent-Id` and
  `Langsmith-Agent-Environment` in its place: both or neither, and never beside `Langsmith-Project`, which LangSmith
  refuses with a 400 error.
- **Langfuse** (https://langfuse.com/integrations/native/opentelemetry): the endpoint
  `https://cloud.langfuse.com/api/public/otel`, or the region's (`us.cloud.langfuse.com`, `jp.cloud.langfuse.com`), over
  HTTP; the page says gRPC is not supported. It authenticates with Basic auth, the public and secret keys joined by
  a colon and base64-encoded, kept in your environment. With the two keys in `LANGFUSE_PUBLIC_KEY` and
  `LANGFUSE_SECRET_KEY`, in a POSIX shell (`tr` keeps the value on one line; `base64` wraps a long one):

  ```sh
  export LANGFUSE_AUTH=$(printf '%s' "$LANGFUSE_PUBLIC_KEY:$LANGFUSE_SECRET_KEY" | base64 | tr -d '\n')
  ```

  and in Windows PowerShell, which has no `base64` command:

  ```powershell
  $env:LANGFUSE_AUTH = [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes("${env:LANGFUSE_PUBLIC_KEY}:${env:LANGFUSE_SECRET_KEY}"))
  ```

  Then:

  ```yaml
  exporters:
    otlp_http:
      endpoint: https://cloud.langfuse.com/api/public/otel
      headers:
        Authorization: "Basic ${env:LANGFUSE_AUTH}"
        # x-langfuse-ingestion-version (read from Langfuse's page on 2026-11-15):
        x-langfuse-ingestion-version: "4"
  ```

- **A local Jaeger, with no account** (https://www.jaegertracing.io/docs/2.23/getting-started/): its all-in-one image,
  `docker run --rm --name jaeger -p 16686:16686 -p 4318:4318 cr.jaegertracing.io/jaegertracing/jaeger:2.23.0`, takes
  OTLP over HTTP on port 4318 and shows traces at http://localhost:16686. No key:

  ```yaml
  exporters:
    otlp_http:
      endpoint: http://localhost:4318
  ```

  Name the exporter in the pipeline as above, `otlp_http`.

`tests/test_otel_collector_recipe.py` reads the configuration from this section, checks it parses and that every
name in it is the Collector's own, and, where an otelcol-contrib binary is named, sends an exported run through it to
a recording receiver on this machine and checks that every span arrives with its ids unchanged.

### 18.2 The recorder's own health

**In onetrace 0.10; not a member of any format.** The recorder keeps counts and timings about itself, never in a record:
`Recorder.health()` gives them, and `Recorder(..., health_out="health.json")` writes them when the run closes, as one
OTLP/JSON metrics document (`onetrace.otel.health_metrics`), to a path outside the run folder (one inside it is
refused before anything is written). Send that file to your backend as you send any OTLP/JSON; the run's own export
(`onetrace export otel`) is unchanged, and the same run still exports to the same bytes.

| Metric | Kind | What it counts |
|---|---|---|
| `onetrace.recorder.steps_written` | sum | receipts written, the close receipt among them |
| `onetrace.recorder.writes_failed` | sum | receipts whose write failed, each recorded as a gap. A write is never retried, so there is no retry count |
| `onetrace.recorder.queue_depth_max` | gauge | the most receipts waiting for the writer at once |
| `onetrace.recorder.queue_drops` | sum | steps `queue="drop"` dropped, the queue full |
| `onetrace.recorder.recording_seconds` | sum | time spent building receipts and writing them |

Each data point carries `onetrace.run_id` and `onetrace.queue`. The times are the recorder's own clock: two runs never
give the same file, and nothing reads it back.

## 19. Recording Hermes Agent

onetrace includes a plugin for [Hermes Agent](https://github.com/NousResearch/hermes-agent) that
writes **one run per Hermes turn** from Hermes' observer hooks. It only observes. It never blocks
or changes a call, and an error inside it never reaches Hermes.

**It needs Hermes Agent 0.22.5 or later.** Below 0.22.5 it records nothing, and says so: loaded by a plugin folder, it
registers no hook and writes one line on stderr, once, and the same in its own log, naming the version found, the
minimum and the fix. By the entry point, Hermes 0.19.0 doesn't load it at all, with a warning of Hermes' own ("has no
register() function"), so nothing of onetrace runs to say it. A pre-release of 0.22.5 counts as below it. Where Hermes'
version can't be read (a source checkout with no install stamp), it records, and says once that it needs 0.22.5 or later.

### 19.1 Install and enable

onetrace 0.11 needs Hermes Agent 0.22.5 or later, installed by Nous Research's own installer, as Hermes
Agent's documentation describes; the `hermes-agent` distribution on PyPI stops before 0.22.5. An older Hermes is
refused, as the section's opening says. This page gives no install line for putting onetrace 0.11 into the
environment Hermes' installer made. A simpler install path, a command that writes Hermes' plugin folder for onetrace,
comes in onetrace 0.12.

With onetrace in Hermes' environment, enable the plugin. Hermes discovers plugins but leaves them off until you enable
them:

```sh
hermes plugins enable onetrace
```

Hermes finds the plugin through onetrace's `hermes_agent.plugins` entry point; enabling it adds
`onetrace` to `plugins.enabled` in Hermes' `config.yaml`. Restart Hermes to load it. Hermes calls
the plugin's `register(ctx)` once at startup.

| Setting | Effect |
|---|---|
| `ONETRACE_HERMES_DIR` | the folder the plugin writes to. Unset: Hermes' data folder for the plugin, `<HERMES_HOME>/plugin-data/onetrace/` |
| `ONETRACE_HERMES_KEEP=1` | keep values: the requests, tool arguments, a subagent's goal, an approval's command and description and a person's prompt as kept inputs; the responses, tool results and a subagent's summary as outputs. Unset, every value is recorded only by its digest |

Runs go under `runs/` in that folder, one folder each. The plugin's own log is `recorder.log`
beside them. Nothing is written anywhere else.

### 19.2 What each run holds

A turn is what Hermes calls one `run_conversation`. Its run opens at the turn's first recorded
event and closes when Hermes reports the turn's end (`on_session_end`), interrupted turns
included. A turn in which nothing was recorded writes no run.

| Hermes | the run |
|---|---|
| a provider request in the agent loop (`pre_api_request`, then `post_api_request`) | a step of kind `model call`, stage `hermes.model_call`: the request as an input by digest, the response as an output by digest, and as assertions the finish reason, the model the response named, the token counts Hermes gives and Hermes' own times |
| a failed provider request (`api_request_error`) | the same step with outcome `error`: the error's type and HTTP status, never the provider's message |
| a tool call (`post_tool_call`) | a step of kind `tool call`, stage `hermes.tool_call`, with its `tool_call` record: the tool's name, Hermes' `tool_call_id` as `call_id`, the arguments and result by digest, and `requested_by` naming the model step that asked for it |
| a blocked or cancelled tool call | the same step with outcome `refused` and no result |
| a tool call Hermes reports as an error | the same step with outcome `error`: the error's type only |
| a delegated child agent's turn (`subagent_start`) | a run of its own, as every turn is, its `agent` with the child's role; each of its steps names the parent's session, turn and onetrace run as constants, `hermes.parent_session_id`, `hermes.parent_turn_id`, `hermes.parent_run`: a link stated by the recorder, not checked by the verifier |
| the child agent's stop (`subagent_stop`) | a step of kind `other`, stage `hermes.subagent`, in the parent turn's run, its `agent` the child's role: the goal by digest, the child's status, its summary and tool-call history (metadata only, as Hermes gives them) by digest, and the child's runs as `hermes.child_runs`; a failed child gives outcome `error`, an interrupted one `refused`. Hermes can report a child's stop after the parent's turn ended: the parent's run waits for it |
| an approval answered (`post_approval_response`) | a step of kind `decision`, stage `hermes.approval`, in the run of the turn it names: the command and description by digest (Hermes redacts them first), the choice as an assertion, the surface, the pattern and the `tool_call_id` of the call it gated as constants |
| a wait for a person (`on_human_input_request`, then `on_human_input_resolved`) | a step of kind `other`, stage `hermes.human_input`, in its session's open turn: its kind (`sudo`, `clarify`, `approval`), the prompt by digest, and how it ended; Hermes never gives the answer |
| Hermes' ids: `session_id`, `turn_id`, `api_request_id`, `tool_call_id`, `task_id` | each step's constants, `hermes.<id>` |
| the turn's end | the close receipt, `ended_by` `exit`; a turn Hermes ended early adds a boundary saying how |
| the agent | the run's `agent`: `Hermes Agent`, on the framework `hermes-agent`, with the installed `hermes-agent` distribution's version, else Hermes' install stamp; a source tree gives none |

A model step's instrument names the provider and the model as requested, with the base URL without
its user info or query, and is marked not rederivable.

### 19.3 What it does not show

Every run says this in its boundaries, so its coverage is `incomplete`:

- **Tools a plugin calls through Hermes' `ctx.dispatch_tool()`.** They fire no tool hooks.
- **The system calls of an `execute_code` script.** Its own `subprocess`, `os` and `shutil` calls
  fire no hooks. The tools the script calls through Hermes are recorded, with no `call_id`.
- **Anything outside the observer hooks**, by Hermes or by another plugin.
- **Auxiliary model calls** (titles, compression, vision): not recorded by this version.
- **The bytes on the wire.** Requests and responses are Hermes' sanitized hook payloads. They leave
  out keys named for credentials and cut long strings and lists. Each digest is of that payload.
  Request middleware runs before the payload is taken, and execution middleware after.
- **A tool result as the model received it.** Another plugin's `transform_tool_result` can change it
  after the plugin records it.
- **The other plugins enabled in the same process.** They can see and change calls. The run names
  them, as Hermes lists them.
- **A checked link between a subagent's run and its parent's.** The link is stated by the recorder,
  not checked by the verifier: Hermes' ids and the onetrace run ids, written as constants
  (`hermes.parent_run` in the child's run, `hermes.child_runs` in the parent's). onetrace-verify
  does not read them, and each run says so in a boundary of kind `stated by the recorder`. A child
  turn that starts before `subagent_start` reaches the plugin, or runs in another process, is not
  linked.
- **An approval or a wait with no answer reported.** An approval request with no response by the
  turn's end, and a wait not resolved by then, are named in a boundary, not recorded as steps. A
  wait for a person in a session with no open turn is not recorded. Hermes' smart (auxiliary
  model) approval asks no person: it gives an approval step whose `hermes.decided_by` says so where
  it answers.
- **Exact times.** A step's receipt time is when the plugin wrote it, after the call ended. Hermes'
  own start and end times are the step's assertions.

Also not shown, and not written into each run:

- **A tool call that never reports its end.** It is not recorded.
- **An approval asked twice.** Where Hermes asks a person, the turn's run holds both the wait
  (`hermes.human_input`, kind `approval`) and the approval (`hermes.approval`): two steps for one
  prompt, with no id shared between them.
- **A turn whose process was killed hard.** Its run has no close receipt, and onetrace-verify reads
  it as not closed. A process that exits normally before a turn's end closes that run, saying the
  turn never ended.
- **Turns that report no end.** Hermes does not report the end of a fork that keeps no history,
  such as its background review. Such a turn's run closes when the process exits, and says so.
- **Whether a credential went with a call.** Hermes' observer payloads do not say. An answered model
  step writes its `model_call.json` as `model-call-record/1.2`, whose `credential` reads
  `not observed: Hermes' observer payloads do not say whether a credential was sent`, and
  `model_usage` from the counts Hermes' payload gives, each it doesn't give `not observed`. The
  request and reply digests are `not observed` too: Hermes gives both through its sanitizer, not as
  sent. A model step that failed writes no record. With keeping off, the record is an output by
  digest only, as every output is; onetrace-verify reads its content where it was kept
  (`ONETRACE_HERMES_KEEP=1`). onetrace-verify 0.9.1 reads a 1.2 record's format NOT-RUN.
- **Hooks Hermes doesn't run.** Under Hermes' safe-worker policy no plugin hook runs, and nothing is
  recorded.

A `telemetry_schema_version` other than `hermes.observer.v1` writes no run. The plugin's log says
so once. An error inside a callback is written once to the log, and the run it touched names it in
a boundary of kind `recorder error`.

### 19.4 Versions tested

Tested on Python 3.11, 3.12 and 3.14 against the source of Hermes Agent `v0.22.5` (commit
`bf0203a794a07aac3ff764972ab9087baa4e4f4e`) and `v0.23.2` (commit
`ae2a81ccc00e9b7c06301523e5bb09608397149c`), each with a scripted endpoint on loopback and no
network calls. Hermes supports only Python 3.14, though its metadata admits 3.11 and later; on 3.11
and 3.12 the tests installed Hermes' dependencies, which it lists for 3.14 only, themselves.

The tests ran each release against a scripted OpenAI-compatible endpoint on loopback, with no model
and no key: Hermes asks for a key string for an endpoint, so the tests give it a fixed placeholder,
which the endpoint never reads. Each run verified with onetrace-verify 0.9.1, with no network calls.
No other Hermes release was tested.

## 20. Recording on what basis a model was chosen

**A route says which model a router chose for a model call, from which candidates, under which catalogue, and on
what basis.** It goes on the receipt of a step of kind `model call`, as its `route` member (format 0.6; the format's
own text is in `format.md`, "Format 0.6"). A model call with no routing gets none.

### 20.1 Your own code chooses: `ctx.route`

Inside a step, `ot.current_stage()` is its context, `ctx` in a `Recorder` stage's function.

```python
@ot.stage("answer", instrument=llm, kind="model call")
def answer(question):
    tier = "strong" if len(question) > 200 else "cheap"
    model = {"strong": "local-large", "cheap": "gpt-small"}[tier]
    ot.current_stage().route(router={"name": "app", "config": {"strong_over": "200"}},
                             chosen=model, basis={"kind": "rule", "label": tier},
                             candidates=["gpt-small", "local-large"],
                             catalogue="models/catalogue.json", query=question)
    return call_model(model, question)
```

- **`router`**: its `name`, `version` where known, and its configuration as `config` (recorded by the sha256 of its
  canonical JSON) or `config_status`, the reason it was not seen.
- **`basis`**: `kind`, one of `classifier`, `rule`, `similarity`, `fallback`, `fixed`; `label`, the router's own name
  for the branch taken; `score` and `threshold` where the router gives them; `step`, the node id of an earlier step of
  kind `decision` that made the choice. With `"private": True`, the label is recorded by its digest only.
- **`query`**: the routed text, recorded by its sha256 only, never as text.
- **`attempts`**: a fallback walk, each `(model, outcome)`, the outcome `ok`, `error: <type>` or `skipped: <reason>`.
  The walk is one step; `route served` reads the last attempt.
- **`gate`**: the onedoor decision reference that allowed the route, recorded as it is.
- **`where`**: `in process` (the default), or `gateway` for what a gateway told you.

A member you don't give is written as `not observed: not given`, so a reader can tell "not given" from "none". A
value out of form is refused, naming it, and `ctx.route` on a step of another kind is refused.

### 20.2 A library router: `ot.route.hook`

```python
route = ot.route.hook(controller.route, router={"name": "routellm", "version": "0.2.0", "config": cfg},
                      basis=lambda model: {"kind": "classifier", "label": model},
                      candidates=["gpt-small", "local-large"], catalogue="models/catalogue.json")
model = route(prompt, "mf", 0.11593)   # the router's own call, its result unchanged
```

`ot.route.hook(fn, ...)` wraps a router's choosing function. Each call records the route from the call (the first
positional argument is the query, by digest; give `query=` to say otherwise) and its result (the chosen model; give
`chosen=` to read it from another result), and leaves it for the next step of kind `model call` written in the same
thread or task. That step takes it, and only that one; `ctx.route` on the step wins.

- **A route the hook cannot build** (a result that is not a model id, say) is not recorded. The router returns as it
  would, and the model step's run says so: a boundary of kind `route not recorded`, naming what was wrong.
- **Not seen:** a router that runs in another thread or process than its model call, and a router's score it does not
  return. RouteLLM computes its strong-win rate and discards it; pass a `basis` function that reads what the router
  exposes, or the score stays absent.

### 20.3 The catalogue

The catalogue is the file your router reads its models from: a JSON object, one entry per model id, each with `id`,
`provider`, `hosting` (`public` or `self-hosted`), `cost`, `context`, `properties` and `aliases`, as `format.md` gives
them. `aliases` lists the provider ids an entry is served as, such as a dated id, so `route served` can read the
response's id against it.
Given as `catalogue=` (its path or its bytes), it is recorded by the sha256 of the file's bytes, and each candidate by
the sha256 of its entry's canonical JSON. With `keep_catalogue=True` the file itself is kept at
`route/<receipt stem>/catalogue.json`, beside `artifacts/`, and `onetrace-verify` checks both digests against it.
`catalogue_version=` names the version you give it. onetrace records the catalogue; it does not rank models or check
prices.

### 20.4 What `onetrace-verify` reads

| Row | What it reads |
|---|---|
| `<receipt>: route` | every member in form, on a step of kind `model call` |
| `<receipt>: route chosen` | the chosen model is among the candidates (NOT-RUN where they were not seen) |
| `<receipt>: route served` | the step's model-call record names the chosen model (or the last attempt's) in its request and response |
| `<receipt>: route attempts` | no attempt after one that answered; on a step that returned, the last answered |
| `<receipt>: route catalogue` | the kept catalogue's digest, and each candidate's entry digest (NOT-RUN where it was not kept) |
| `decisions: the route's gate: <receipt>` | with `--decisions EXPORT`: the gate's decision is in the export, and its `action.model` is the chosen model |

`onetrace.sdk_verify` reads the first five the same way. **onetrace-verify 0.6.1, 0.7.0, 0.7.1 and 0.8.0 read a run
with a route as they read the same run without one:** exit 0, no FAIL row, measured on the format's vectors
(`tests/format_0_4/`, A227 to A233 and R322 to R331), each built from its PyPI sdist by hash, with no network calls but
the downloads.

### 20.5 What a route does not show

A route records what the router said it chose and on what basis. It does not show the choice was right, or that the
router's reason is its real reason. `route served` shows the record and the route agree, not which model a provider
ran, and it compares ids as written, never by prefix: a provider that answers `gpt-4o-2024-08-06` for a request
naming `gpt-4o` reads FAIL, unless the kept catalogue lists that id in the `gpt-4o` entry's `aliases`. **Not yet
recorded:** a gateway's own decision (LiteLLM's proxy, vLLM Semantic Router, Kong, Plano), the
routing headers a gateway sends back, onetrace-auto hooks on LiteLLM's `Router`, RouteLLM or semantic-router, a
framework's branch or fallback as a route, and the route in `onetrace export otel`.

## 21. Redacting a field of an output

**Format 0.6, onetrace 0.10.** A value inside a stage's JSON output that must never be kept, a customer's email,
say, can be recorded by its digest alone:

```python
rec = Recorder("runs/r", declared_stages=["answer"], redact=[
    {"stage": "answer", "output": "answer.json", "pointer": "/user/email"},
    {"stage": "answer", "pointer": "/items/0/token"},          # every JSON output of the stage
])
```

- **The rule** is the path rule of a mask's `fields` (section 10, `--mask`): the stage, the output's name (left out
  for every JSON output of the stage), and an RFC 6901 JSON pointer into it. `redact=` also takes an
  `onetrace-redact/0.1` file, `{"format": "onetrace-redact/0.1", "fields": [...]}`.
- **At the write,** each value a pointer reaches is replaced in the output's text by
  `{"onetrace.redacted":"sha256:<hex>"}`, the sha256 of the value's bytes exactly as written. Every other byte of
  the output stays as written. The output's digest, and the chain, cover the redacted bytes, so the run verifies
  under any onetrace-verify, and no file of the run holds the value.
- **The receipt** names what it redacted, under `redacted`: each `{output, pointer, digest}`.
- **A rule that reaches nothing** in the run is named in the close receipt's constant
  `onetrace.redaction_unmatched`, as `<stage>: <output or *> <pointer>`.
- **Refused, before anything is written:** a rule naming an undeclared stage, a pointer that isn't one, `""` (the
  whole output), and a record's own file (`model_call.json`, `embedding_call.json`, `.steps.json`). **At the
  write:** an output a rule names that isn't JSON, a JSON output with a duplicate key, and a streamed output
  (`write_stream`, `write_file`): a redacted output is written whole, with `ctx.write`.
- **onetrace-verify's row,** `<receipt>: redacted`: the receipt is authoritative. Each entry's output, where it was
  kept, holds at its pointer the marker with the entry's digest, or the row fails; an output not kept reads NOT-RUN.
  A marker-shaped object the receipt doesn't name is the app's own value, and the row says so. The row never says
  what a redacted value was.

**What it does not do.** A digest of a short or guessable value (a yes or no, a small number, a known list) can be
found by trying each value: redaction keeps the value out of the files, not out of reach of a guess. An input is
never stored, only its digest (section 7); a field of it is redacted where it was written, as an earlier stage's
output. The value the stage's own code returned is not changed in memory.

## 22. What the model saw: a model call's context

**Format 0.6, onetrace 0.10.** On a step of kind `model call`, `ctx.context(sources, assembled=None, budget=None)`
records what the call's context was assembled from, each source by its digest, never its text:

```python
ctx.context([
    {"name": "system", "kind": "system", "content": system_prompt, "status": "kept"},
    {"name": "doc-2", "kind": "retrieved", "content": doc2, "status": "dropped", "reason": "over the token budget"},
    {"name": "history", "kind": "history", "content": history, "status": "summarised", "kept": summary},
], assembled=prompt_as_sent, budget=8000)
```

- **A source** is its `name` (each once), its `kind` (`system`, `user`, `history`, `memory`, `retrieved`,
  `tool result`, `other`), its `content` (bytes or text, hashed and never kept), its `status` (`kept`, `truncated`,
  `summarised`, `dropped`), and, for a source truncated or summarised, `kept`: what went in, hashed too. A `reason` is
  kept as written.
- **The receipt's `context`** holds each source as `{name, kind, digest, status}`, with `kept_digest` and `reason`
  where given, in the order given; `assembled_digest`, the digest of the context as sent, and `budget`,
  `{"tokens": "<n>"}`, where given.
- **Refused:** a step of another kind; a kind or status outside its list; `kept` on a source kept whole or dropped,
  or none on one truncated or summarised; a name given twice.

**What it does not show.** The digests show which content went in, as the app gave it, not that the app gave all of
it, nor how a token count was reached. onetrace-verify's row, `<receipt>: context`, reads its form only: each
source's members and types, and the digests' form; never that the context is what the model saw. onetrace-verify
0.9.1 reads a run that holds it exit 0, with no row about it.
