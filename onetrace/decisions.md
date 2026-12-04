# Recording which onedoor decision allowed an action

A step that takes an action can record which [onedoor](https://onedoor.example) decision allowed
it, and the record proves it: anyone can check, with no network calls, that the decision exists
unaltered, that it permitted this step, and, where a bound permit was used, that the permit covered
exactly the action the step recorded. onetrace never imports onedoor — the small, stable pieces it
needs are vendored as standard-library code (`onetrace.onedoor_ref`) and tested against onedoor's
own published vectors.

## Declaring the gated steps

A run declares which of its steps must be gated:

```python
@ot.run(stages=["approve_payment"], gated_stages=["approve_payment"])
def main():
    ...
```

`Recorder(..., gated_stages=[...])` does the same. Each gated stage must be a declared stage. The
declaration is written into the run's manifest. A gated step that records no decision is a finding
the verifier names, not a silence. A step not declared gated may still cite a decision.

## Recording the decision inside the step

Inside a decorated step, after onedoor answers and before the action:

```python
ot.decision(ref, permit=None, action=None)
```

- `ref`: the `onedoor-decision-ref/1` object onedoor returns (`request_id`, `decision_digest`,
  `verdict`, `issuer`), recorded verbatim. A step may record more than one — a proposal, then its
  resumption — and they are kept in call order.
- `permit`: optional, the bound permit's compact JWS, where one was issued. It is recorded verbatim
  so its signature can be re-checked later.
- `action`: optional, the action object the step is about to send. It is recorded **by digest
  only** — the digest the bound-permit profile uses (domain tag `aadp:action:v1`, one zero byte,
  the JCS form of the object, SHA-256, base64) — never the object itself. An action object's numbers
  are **decimal strings**, as onedoor's vectors have them (`"amount_eur": "40.00"`); a float in an
  action is refused and named, never canonicalised.

These go in the receipt's optional `authorization` block. A run that records no decision writes
receipts byte-identical to 0.4.0.

## What onetrace-verify checks

Five rows, each PASS, FAIL or NOT-RUN, never guessed. They appear only when a run declares gated
stages or cites a decision; a run verified without any is read exactly as before.

| row | PASS | FAIL | NOT-RUN |
|---|---|---|---|
| gated steps cite a decision | every declared gated step cited one | a gated step cited none | no `gated_stages` declared |
| references are well formed | each is `onedoor-decision-ref/1` | one is malformed | no references |
| a step that acted cites a permitting decision | its last reference's verdict is `permit` | it acted on a `deny` or `propose` | no references on an acting step |
| the permit covers the recorded action | the signature is valid for an issuer in `--permit-issuers`, the action digest equals the step's recorded action, and the step ran within the permit's lifetime | any of these fails | no permit recorded, or no issuer key given |
| the decision is in the export | `--decisions <export.jsonl>` (with its `.sha256` sidecar) given, and every reference matches a row by digest | a digest mismatch, not in the export, or the export is damaged | no export given |

The last row reuses onedoor's own five outcomes. With no export and no permit, the record can still
show that a gated step cited a permitting decision; the rows that need more read NOT-RUN, so nothing
reads as checked that was not.

```
onetrace-verify --decisions decisions.jsonl --permit-issuers issuers.json runs/<run_id>
```

The permit issuer's Ed25519 public key is read from `--permit-issuers`, an `onedoor-issuer-trust/1`
file, separate from the run-signing `--trust` file: the permit issuer is a different trust domain
from the run's signer, and the `onetrace-trust/0.1` file carries key fingerprints, not public keys.
The run-signing `--trust` file is never read for an issuer, and an issuer key is never read from the
run. The file names each issuer and its 64-hex Ed25519 public key:

```json
{
  "format": "onedoor-issuer-trust/1",
  "issuers": [
    {"issuer": "https://onedoor.example/payments-issuer",
     "alg": "ed25519",
     "public_key": "03a107bff3ce10be1d70dd18e74bc09967e4d6309ba50d5f1ddc866412553..."}
  ]
}
```

When `--decisions` is given without `--permit-issuers`, the permit row reads NOT-RUN, naming the
missing `--permit-issuers` file, so a permit is never read as checked when its issuer key is absent.

## Which approval packet an approval reached

Where a person approved the action through onedoor, onedoor's decision can say which approval packet the approval
reached. Record that beside the decision:

```python
ot.decision(ref, approval_presented=member, packet=raw)
```

- `approval_presented`: the member as onedoor gave it, recorded in the decision's entry beside `ref`.
  - `packet_digest`: `sha-256=:`, standard base64 of 32 bytes with its padding, then `:`.
  - `packet_format`: the packet's format name. One this reader does not know is recorded, and the verifiers say so.
  - `basis` (optional): `presented` or `stated_by_caller`.
  - `renderer`: `<name>/<version>`, present only where `basis` is `presented`.

  Anything else is refused before the receipt is sealed, naming what broke the form.
- `packet` (optional, only with `approval_presented`): the packet's bytes as onedoor gave them. They are kept at
  `authorization/<receipt stem>/approval-<n>.json`, `<n>` the entry's place in the step's decisions, only where the
  step keeps inputs (`keep_inputs`, or `ONETRACE_AUTO_KEEP=inputs`). They are kept verbatim and never redacted, since
  a redacted packet would no longer match its digest, and never fetched. The packet holds the action as onedoor drew
  it. Where a copy holds the packet, anyone who can read the copy can read the packet:
  - a run sent to S3 or to Azure Blob Storage (`runs=`, `onetrace sink retry --to`) holds the packet's bytes;
  - a console stores them but does not serve them back with the run (onetrace-console 1.0.1);
  - an OpenTelemetry export (`onetrace export otel`) holds none of it: not the bytes, the file's name or the digest.

Both verifiers give two rows for each decision entry holding the member:

- `decisions: approval presented`: PASS where the member is of its form, with the words for its basis and no more:
  `the vote came through a presenting channel (basis presented)`, `the digest is the caller's word (basis
  stated_by_caller)`, or `no basis recorded`. NOT-RUN for `a packet format this reader does not know`, naming it.
  FAIL where the form breaks, naming what broke it.
- `decisions: approval presented, the kept packet`: PASS where the kept packet's digest is exactly the recorded
  `packet_digest`. FAIL on a difference, or where the packet holds a number, a duplicate key or a key outside the
  BMP. NOT-RUN where none is kept: `no packet kept (the run's keep setting)` where the step keeps no inputs, `no
  packet kept (the app passed none)` otherwise.

`basis` `presented` means the vote came through a presenting channel, a key or a link onedoor issued. It does not
mean the approver looked at the packet.

## What this does not claim

- A citation shows that the run names an existing, unaltered decision. It does not show that every
  action was gated, only that every declared gated step cited one.
- A permit check shows the decision covered the action object the step recorded. It does not show
  that the receiving system received exactly that object; that is the recipient's own check.
- `approval_presented` and a kept packet that matches it show which packet an approval reached, not that its
  content was displayed to the approver, or read.
- Nothing here says a decision was right.
