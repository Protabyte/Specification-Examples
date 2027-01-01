# WeatherByZip: from a requirement to evidence, and from evidence to a choice

Two questions: how does a rule become something that can be checked, and what may you conclude from a pass? Start with the [first small demonstration](FIRST-DEMO.md) if you haven't.

## A. One requirement, followed to what was observed

| Step | Where | What it says |
|---|---|---|
| Scenario | [weather.feature](specification/weather.feature), "Provider unavailable" | The answer is `PROVIDER_UNAVAILABLE`, with no weather fields |
| Requirement | [CONTRACT.md](specification/CONTRACT.md) | The same answer, **and** exactly one provider request for each valid request, with no retry |
| Expected answer | [oracle.json](verification/oracle.json), case `provider-disconnect` | Status 503, `PROVIDER_UNAVAILABLE`, one `GET /observations/00123` |
| Observed, first C# version | The author's record | Status and body right. **Four** provider requests. 42 of 43 |
| Observed, corrected C# version | The author's record | Status and body right. One request. 43 of 43 |

**What this shows**

1. **The scenario alone would have passed the defective service.** It doesn't mention the number of requests. The contract does. The question to ask while reading a scenario is: "How many times may the provider be called when it fails?"
2. **The caller couldn't see the defect.** Both answers were identical. Only the provider, which counts on its own side, showed the difference.

**Four things to keep apart**

| | Here |
|---|---|
| Requirement | One provider request |
| Observation | Four, then one |
| Result of the check | Fail, then pass, for this case and that source |
| Acceptance by someone who relies on it | **None.** A pass doesn't accept a service for use |

## B. Which service may be chosen?

Nobody has written a policy for this example. So the table answers one question only: what was recorded for these services? All dates are UTC.

| Service | Recorded 43-case result | By | How close to the files here |
|---|---|---|---|
| Python | 43 of 43 on macOS, 1 January 2027 | A session that didn't write it | The one-line description at the top differs |
| Python | 43 of 43 on macOS, 29 December 2026 | Author | Same service file |
| TypeScript | 43 of 43 on macOS, 29 December 2026 | Author | Same service file |
| C# | 43 of 43 on macOS, twice, 29 December 2026 | Author of the correction | Same service file |
| Go | 43 of 43 on macOS, 29 December 2026 | Author | Same service file |
| Rust, older lock file | 43 of 43 on macOS, 29 December 2026 | Author | Same program, **other dependencies** |
| **Rust, as published here** | **No run recorded with this lock file** | - | - |

Python and TypeScript also passed 43 of 43 on Linux, run by the party that fixed the expected answers. Those copies differ only in the one-line description at the top.

**No row is a run of the repository as it is published now.** "Same service file" means that the service file is identical. The result itself is older.

**Why Rust has two rows.** The program is the same, but `serde_json` moved from 1.0.140 to 1.0.157 because of published advisories. The earlier result stays true for the earlier lock file and says nothing about the new one.

**No choice is made here.** Several services have a recorded pass, and nothing recorded prefers one. What would settle it is a policy:

- **If it accepts earlier results for the same or nearly the same source,** and asks for a run by someone other than the author: Python and TypeScript have one. That is no outside certification.
- **If it also accepts the author's own earlier results:** C# and Go have one too.
- **If it asks for evidence on exactly the published version:** none of the five has it. For Rust there isn't even an earlier result with the published dependencies.

Without such a policy, no service here is cleared for use.

A choice would then name the exact source and lock file, the policy, the evidence, and the person who decided.

## Known gaps

- **C#, slow 404.** If the provider sends status 404 at once and then a slow body, the C# service can time out and answer `PROVIDER_UNAVAILABLE` instead of `UNKNOWN_ZIP`. This was found by reading. No case covers it, and it isn't corrected yet.
- **Whole numbers.** The contract wants whole numbers from the provider. The services check them after conversion to floating point, so a fraction too small for that format can pass as whole. No case covers this.
- **Provider requests.** The limits of what the made-up provider can see are on the [demonstration page](FIRST-DEMO.md#what-this-doesnt-show).
- **Startup checks.** After each wrong setting, the service ended with a nonzero exit code within the waiting time. That shows neither why it ended nor whether it listened briefly.
- **The scenario "Provider unavailable"** is broader than the rule. Some failures of the provider have other codes. The contract decides.
