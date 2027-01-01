# WeatherByZip: a first small demonstration

One Python service, 43 cases, and one planted mistake that the cases have to catch. You need Python 3.12 or later, a POSIX shell, and nothing else. There is no package to install. The example is designed to talk only to your own computer (loopback). Nothing here enforces that. The weather provider is made up. It also counts the requests it gets.

## What you will see

| Case | Request | Expected answer | Requests at the provider |
|---|---|---|---|
| `fresh-boundary` | `/weather/00123`, data exactly 900 seconds old | 200 with the weather | 1 |
| `short` | `/weather/0123` | 400 `INVALID_ZIP` | **0** |
| `stale-901` | `/weather/00123`, data 901 seconds old | 503 `STALE_OBSERVATION` | 1 |
| `provider-disconnect` | `/weather/00123`, the provider hangs up | 503 `PROVIDER_UNAVAILABLE` | **1** |

The rules are in the [contract](specification/CONTRACT.md). The expected answers are in [oracle.json](verification/oracle.json).

## Try it

Start in the `weather` folder.

```sh
OUT=$(mktemp -d)
```

**1. Run all 43 cases.**

```sh
python3 verification/verify.py --label python --output "$OUT/python.json" -- python3 src/python/service.py
```

**2. Show the four cases from the table.**

```sh
python3 -c 'import json,sys; [print(c["id"], c["actual"]["status"], json.dumps(c["actual"]["body"]), "requests:", len(c["actual"]["calls"]), "pass" if c["pass"] else "FAIL") for c in json.load(open(sys.argv[1]))["cases"] if c["id"] in ("fresh-boundary","short","stale-901","provider-disconnect")]' "$OUT/python.json"
```

**3. Make a wrong copy of the service.** One comparison changes, so data of exactly 900 seconds counts as too old.

```sh
python3 -c 'import pathlib,sys; s=pathlib.Path("src/python/service.py").read_text(); assert s.count("now - observed_at > 900")==1; pathlib.Path(sys.argv[1]).write_text(s.replace("now - observed_at > 900","now - observed_at >= 900"))' "$OUT/wrong.py"
```

**4. Check the wrong copy.**

```sh
python3 verification/verify.py --label wrong --output "$OUT/wrong.json" -- python3 "$OUT/wrong.py"
```

**Expected:** step 1 ends with 43 passed and exit code 0. Step 4 ends with exit code 1 and exactly one failure, `fresh-boundary`.

## What was recorded

One run on 1 January 2027 (UTC), on macOS 26.5.2 with Python 3.14.8 on Apple silicon. The run's own record says that connections to other computers were blocked. Nobody else has verified that.

| | Result | Exit code |
|---|---|---:|
| The service | 43 of 43 | 0 |
| The wrong copy | 42 of 43. Only `fresh-boundary` failed | 1 |

- **Who:** an AI session that didn't write the service made the run. Another AI session, which didn't see the run, compared every saved answer with the expected answers and came to the same counts. Both work for the owner of this project. This is no outside certification.
- **What exactly was run:** a private copy. Its service differs from the one here only in the one-line description at the top of the file. Its contract differs only in the introduction, and its expected answers only in the contract digest they name. The check program and the scenarios are identical. The files here were not run again.
- **Time:** 23 minutes and 21 seconds from opening the page to the first result. That includes preparation and a written statement before the start. The four steps took about 1.4 seconds. Nobody has measured how long a new developer needs.
- **Receipt:** the record of this run is kept privately. Its SHA-256 is `6929aeed280d800a4b21e13baeec63390ffe3a21599511844270aeca7f06fbca`.
- A saved report names neither its date nor the source it belongs to. Keep your own note of both.

## What this doesn't show

- **Everything that reaches the provider.** The made-up provider records GET and POST requests until the service has answered, a body only if the request states its length, and one marker header. A request with another method, a body sent in chunks, another forwarded header or a later request would go unnoticed. So "1" and "0" in the tables are counts of what it can see, and no proof about the whole network.
- Anything about the other four services, real weather, load or security.
- Conformance with the Protabyte specification.

Next: [what a hidden fourth request teaches](WALKTHROUGH.md).
