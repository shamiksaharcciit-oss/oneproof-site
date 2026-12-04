# Storage: a run in a bucket

A run folder is immutable files whose integrity is in the files themselves — the chain, the
digests, the signature. So a finished run can live in an S3-compatible bucket, apart from any
console, and a reader verifies it on every read. The bucket **verifies nothing; the reader does.**

The client is the optional `onetrace[s3]` extra. Without it, an `s3://` destination is refused,
naming the extra; a local destination needs none of it.

## Sending a run to a bucket

Name the destination with `ONETRACE_RUNS`, so a deployment turns it on without changing the code:

```
ONETRACE_RUNS=s3://my-bucket/runs  python pipeline.py
```

or on the run itself:

```python
@ot.run(runs="s3://my-bucket/runs")
def main():
    ...
```

`Recorder(runs=…)` does the same. A local path there (or none) writes runs locally as always.

The run is **written and sealed locally first**, exactly as a local run is. When it closes, the
sealed folder is uploaded, then the run's index entry (below), read back byte for byte, then **the
manifest last**, so the last byte to reach the bucket is the one that names the chain head: a reader
sees a whole run, its index entry beside it, or no run, never half of one. Where the index entry can't
be written or reads back otherwise, no manifest is written and the run is not delivered. Each object's
checksum is set to the file's sha256 — the S3 checksum header where the endpoint stores one, else a
`<key>.sha256` sidecar beside the object.

The manifest gains a `sink` member saying whether the upload was delivered:

```json
"sink": {"delivered": "true", "objects": "7"}
```

The **bucket, the endpoint and the credentials are never recorded.** The client reads its
credentials from its own environment and credential files (the standard ones the S3 client uses),
never from onetrace's own configuration; onetrace records no credential and no endpoint in the run.

A run with no sink writes the same bytes it always did: the `sink` member is absent, and the record
format is unchanged.

## The index object

Beside the runs, one small object per run — `<prefix>/_index/<run id>.json` — carries the run id,
the pipeline, the chain head, the first step's instrument, the run's time, the verdict it recorded
(when it recorded one) and the kept-files count. A console lists runs from these without fetching a
whole folder.

## When the upload does not go through

A failed upload never loses the run: it is **recorded, not silent.** The failure is reported on
stderr and in the manifest's `sink` member, and the local folder stays:

```json
"sink": {"delivered": "false", "objects": "0", "note": "the run was not delivered",
         "reason": "EndpointConnectionError"}
```

Upload it later, from where it was recorded:

```
onetrace sink retry ./runs/<run id>
```

`sink retry` reads the destination from a `.sink` file beside the folder (a local operational file,
not part of the record and never uploaded), or takes `--to s3://bucket/prefix`. A delivered run's
local copy stays unless `--sink-remove` is given.

## Reading a run back

Verify a run in the bucket as you would a local one:

```
onetrace sink verify s3://my-bucket/runs/<run id>
```

It fetches the run into a temporary folder, checks each object against its stored checksum or its
`.sha256` sidecar, and runs the verifier over it, reporting as the verifier does. `onetrace-verify`
itself stays file-only: it reads a folder, never a bucket.

## Streaming into the same bucket

A run may stream its receipts to the same bucket as they are produced
(`stream_to="s3://my-bucket/runs"`, or `ONETRACE_STREAM_TO`), so a run interrupted partway still
leaves its partial chain in storage. A streamed receipt is written under the run's own prefix,
**byte-identical to the one the sealed upload carries.** See [streaming](streaming.md).

## Lifecycle lives in the bucket, not in onetrace

The runs are plain objects, so the bucket's own lifecycle rules — not onetrace — move old runs to
colder storage, or delete them, when a team decides. A team can keep the small receipts for years
and let the larger kept inputs and outputs expire sooner, by prefix; the verifier reads a run whose
kept files are gone as "outputs not kept", a verdict it already knows. onetrace writes the runs and
reads them; it does not manage the bucket.

## Sending a run to a console

The same variable, or `runs=`, may name a console's intake instead of a bucket. The run is written and sealed
locally as always, then sent at its close, in one request, `POST <address>/v1/runs`, its body one tar archive of the
folder. No extra is needed: the standard library sends it.

**Sending a run to a console needs onetrace-console 1.0 or later.** 0.9.x stores formats up to 0.5 and refuses a 0.6 run with 422; if you send runs to a 0.9.x console, stay on onetrace 0.9.x until you upgrade it.

```
ONETRACE_CONSOLE_TOKEN=<an ingester's token>  ONETRACE_RUNS=https://console.example  python pipeline.py
```

- **The address** is `https://`, or `http://` on 127.0.0.1, ::1 or localhost only; it carries no user information,
  query or fragment. Any other is refused before the run starts, naming its scheme and host.
- **The token** is read from `ONETRACE_CONSOLE_TOKEN` when the run is sent, and from nowhere else, and is sent only
  as `Authorization: Bearer <token>`. It is never written: not in the run folder, the `.sink` file, the manifest or
  any message. The console's admin makes and revokes it: `onetrace-console token create <principal>` and
  `onetrace-console token revoke <id>`.
- **What is sent:** every file of the folder in path order, but the local-only `.lock`, `.sink` and journal files;
  the manifest without its `sink` member; and a `SHA256SUMS` covering the files, where the folder holds none. The
  same folder gives the same bytes every time.
- **The answer:** `200` is delivered, a run the console already held included; `408`, `500`, `503` and no answer are
  tried at most 3 more times, after the answer's `Retry-After` up to 300 s, else after 2, 8 and 30 s; every other
  answer is refused and never retried, and a redirect is never followed. A run the console finds contradicted is
  still delivered, its verdict recorded.
- **Where the outcome is:** the `.sink` file's last line (`delivered` with `run_key`, `check_verdict` and, where the
  console gives it, `stored`; `refused: <code>` with the console's words; or `pending: <n> attempts, last <when>`),
  and the manifest's `sink` member, as for a bucket. A run not delivered is said on stderr and its folder kept:
  `onetrace sink retry ./runs/<run id>` sends it again to the address in its `.sink` file, or to `--to <address>`,
  and refuses a folder that still holds `.lock`.

## Sending a run to an Azure Blob Storage container

The same variable, or `runs=`, may name an Azure Blob Storage container:

```
ONETRACE_RUNS=az://<account>/<container>/<prefix>  python pipeline.py
```

The client is the optional `[azure-blob]` extra, installed by hash beside the `[azure]` extra's locks:

```
pip install --require-hashes -r requirements-crypto.txt -r requirements-azure.txt -r requirements-azure-blob.txt
```

Without it, an `az://` destination is refused before anything is written, naming the extra. A destination holding
`?`, `@` or `#`, or naming no account or container, is refused too: a SAS token, a key or a user never travels in a
destination.

- **The order:** the run is written and sealed locally first. At close each file of the folder is created with
  `If-None-Match: *` and read back, its sha256 compared with the local file's, before the next; then the run's index
  entry, read back; then the manifest, last. A container holding a run's manifest holds all of it. Each blob carries
  its sha256 as metadata, `onetrace_sha256`.
- **A blob is never written over:** one already there with the same bytes counts as sent; one with other bytes stops the
  send. So does a read-back that differs, or a write the service refuses. The manifest's `sink` member then says the
  run was not delivered, the reason goes to stderr, and the folder is kept.
- **Identity:** only `ManagedIdentityCredential` (an Azure VM or service's own identity) or
  `WorkloadIdentityCredential` (federation, used where `AZURE_FEDERATED_TOKEN_FILE` is set), never a secret. The send
  is refused, before anything is written and again before the first write, while any of these is set:
  `AZURE_CLIENT_SECRET`, `AZURE_CLIENT_CERTIFICATE_PATH`, `AZURE_CLIENT_CERTIFICATE_PASSWORD`, `AZURE_USERNAME`,
  `AZURE_PASSWORD`, `AZURE_STORAGE_CONNECTION_STRING`, `AZURE_STORAGE_KEY`, `AZURE_STORAGE_SAS_TOKEN`. The last three
  aren't read by the SDK the extra installs; a key there still means one was meant to be used. The variables the
  platform sets for an identity are not refused: `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`, `AZURE_FEDERATED_TOKEN_FILE`,
  `IDENTITY_ENDPOINT`, `IDENTITY_HEADER`, `MSI_ENDPOINT`, `MSI_SECRET`.
- **The role:** `Storage Blob Data Contributor` on the container, or a custom role with blob read, write and create.
  Delete is never needed.
- **The account, the container and the credential are never recorded.** Errors name the account, the container, the
  blob, the HTTP status and the credential's class, never a response body or a token.
- **Again and back:** `onetrace sink retry ./runs/<run id>` sends a run whose send stopped again, from its `.sink`
  file or `--to`; the blobs already sent count as sent. `onetrace sink verify az://<account>/<container>/<prefix>/<run
  id>` fetches the run into a temporary folder, checks each blob against its `onetrace_sha256`, and verifies it as
  onetrace-verify verifies a local folder.

## What the sink does not claim

- **A bucket verifies nothing; the reader verifies on every read.** Storage location does not change
  what a record proves. A tampered object is caught when a reader verifies the run, not at rest.
- **A delivered run is the same record as the local one.** The sink uploads the sealed folder and
  changes no receipt; the only addition is the manifest's optional `sink` member, which names no
  endpoint and no credential.
- **An object's checksum guards the transfer, not the record.** The chain, the digests and the
  signature are what prove the run; the per-object sha256 only catches an object damaged in the
  bucket, on the way back.
- **A console's `200` says it holds the run, not that the run is right.** Its `check_verdict` is the console's
  reading, recorded as given; the sink does not fail a send on it.
- **A container's create-only write shows that no blob was written over, not that the container keeps it.**
  Lifecycle rules, immutability policies and deletion are the account's; the reader verifies on every read.
