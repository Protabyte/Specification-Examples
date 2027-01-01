# Protabyte examples

How do you know five services follow the same rule? Start with the [weather contract](weather/specification/CONTRACT.md) and its [scenarios](weather/specification/weather.feature). Python, TypeScript, C#, Go and Rust each have their own service. All of them use a synthetic provider. Check the freshness boundary and how many times the service contacts the provider.

**New here? Start with the [first small demonstration](weather/FIRST-DEMO.md):** Python only, no packages, four steps. The [walkthrough](weather/WALKTHROUGH.md) then shows what a pass does and doesn't tell you.

This is an experimental teaching example, not production code. It uses no live weather data.

## Results

The author ran the checks in this table on macOS (Apple silicon) on 29 December 2026 (UTC). Every service faces the same cases and the same expected answers.

| Service | Runtime | HTTP cases | Startup checks | Slow provider |
|---|---|---:|---:|---:|
| Python | Python 3.14.8 | 43 of 43 | 11 of 11 | 2 of 2 |
| TypeScript | Node 26.7.0 | 43 of 43 | 11 of 11 | 2 of 2 |
| C# | .NET SDK 10.0.400 | 43 of 43 | 11 of 11 | 2 of 2 |
| Go | Go 1.27.5 | 43 of 43 | 11 of 11 | 2 of 2 |
| Rust (original lockfile) | Rust 1.101.0 | 43 of 43 | 11 of 11 | 2 of 2 |

**Runs by someone other than the author:** Python, 43 of 43 on macOS on 1 January 2027, together with a [planted mistake that was caught](weather/FIRST-DEMO.md#what-was-recorded). Python and TypeScript, 43 of 43 on Linux in December 2026. All used private copies. Their service files differ only in the one-line description at the top. Authors and reviewers of this example are AI sessions working for the same owner. None of this is an outside certification.

**No run of Rust as published here is recorded.** The Rust results above used `serde_json` 1.0.140. The published source uses 1.0.157 and builds offline with the updated dependencies cached. The earlier runtime counts do not establish results for the changed lockfile.

**The cases found a real defect.** The first C# version passed 42 of 43. When the provider closed the connection without an answer, .NET's `HttpClient` repeated the request on its own, and the provider was called four times. The contract allows one call. The caller got the right error either way, so only the count of provider requests showed it. The case is `provider-disconnect`. In that case the corrected service makes one request and no second attempt. Requests rejected during input validation, such as an invalid ZIP, do not call the provider. A separate gap in the C# service, a slow 404 answer, is [still open](weather/WALKTHROUGH.md#known-gaps).

The [provider](weather/specification/provider.schema.json), [success](weather/specification/response.schema.json) and [error](weather/specification/error.schema.json) schemas define the payload shapes. The contract also specifies timing, request counts and ZIP matching.

## Run the checks

You need the runtime of each service you want to check, Python 3.12 or later for the checks themselves, and loopback access. Start in a POSIX shell in this directory.

```sh
cd weather
out=$(mktemp -d)
echo "$out"
```

Build C#, Go and Rust. Cargo downloads the packages named in `Cargo.lock` from crates.io. The other services use only their standard libraries.

```sh
dotnet build src/csharp/WeatherService.csproj -c Release -o "$out/csharp"
(cd src/go && go build -o "$out/weather-go" .)
cargo build --locked --manifest-path src/rust/Cargo.toml --target-dir "$out/rust"
```

Run the HTTP cases. Each command writes a JSON report and lists the cases that fail.

```sh
python3 verification/verify.py --label python --output "$out/python.json" -- python3 src/python/service.py
python3 verification/verify.py --label typescript --output "$out/typescript.json" -- node --experimental-strip-types src/typescript/service.ts
python3 verification/verify.py --label csharp --output "$out/csharp.json" -- dotnet "$out/csharp/WeatherService.dll"
python3 verification/verify.py --label go --output "$out/go.json" -- "$out/weather-go"
python3 verification/verify.py --label rust --output "$out/rust.json" -- "$out/rust/debug/weather-by-zip"
```

`verification/verify_config.py` starts the service with one wrong setting at a time and checks that it ends with a nonzero exit code within the waiting time. It doesn't show why the service ended, or whether it listened briefly. `verification/probe_timeout.py` checks a provider that answers too slowly. Both take `--output` and the same service command, without `--label`.

## Limits

- Known gaps are listed at the end of the [walkthrough](weather/WALKTHROUGH.md#known-gaps).
- The made-up provider records GET and POST requests until the service has answered, a body only if the request states its length, and one marker header. Other methods, bodies sent in chunks, other forwarded headers and later requests would go unnoticed.
- The example is designed to use only loopback. Nothing in it enforces that.
- The Python program runs the cases. The feature file illustrates the rules and is not executed.
- HEAD responses, malformed HTTP, load, live weather accuracy and production security are outside the example.
- The TypeScript service runs with type stripping. A separate strict type check passed with TypeScript 5.9.3 and Node declarations 24.13.2.
- Passing these cases is no statement of conformance with the Protabyte specification.


## Rust dependencies

[Cargo.lock](weather/src/rust/Cargo.lock) pins 48 external packages. The downloaded crate archives matched all 48 recorded SHA-256 checksums. No dependency source or compiled library is bundled. The original licenses continue to apply to these dependencies.

| License expression reported in crate metadata | Packages |
| --- | ---: |
| MIT OR Apache-2.0 (either order) | 26 |
| Unicode-3.0 | 18 |
| Unlicense OR MIT | 1 |
| MIT | 2 |
| (MIT OR Apache-2.0) AND Unicode-3.0 | 1 |

The checks cover archive integrity and declared licenses. A package-name search of the [RustSec database](https://github.com/RustSec/advisory-db/tree/488409539a41dad06af92ce9b896740d80d25e19) on December 28, 2026 identified RUSTSEC-2026-0649, RUSTSEC-2026-0650 and RUSTSEC-2026-0659 against the earlier serde_json pin. The updated version meets all three patched ranges. No other matched advisory covered a locked version. This was a metadata review, not a cargo-audit run. Before deployment, review the locked versions against current advisories and retain required notices if redistributing a build.

## License

[Apache License 2.0](LICENSE) · [Notice](NOTICE.md)
