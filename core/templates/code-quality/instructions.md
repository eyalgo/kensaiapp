# Run code-quality measurement

This product includes a local code-quality measurement command. The command reports source size, function complexity and duplication. For selected Shell source, the command also reports ShellCheck findings. The command also judges each production file and each test file against its language's size budget for that kind of file.

## Install the pinned prerequisites

Install the exact runner, analyzer and parser-shell prerequisites listed below, except ShellMetrics, which ships inside the measurement command. Every analyzer is required. An analyzer that is not installed fails the measurement, and each measurement it would have made is reported as not measured. An incompatible installed version also fails the measurement.

| Prerequisite | Required version or identity | Purpose |
|---|---|---|
{prerequisites}

Install prerequisites for {environment}:

```bash
{installation}
```

Install prerequisites for macOS on Apple silicon. These commands need `curl`, Python 3, Node 18 or later and Rust's `cargo` already on the machine; `brew install node rust` installs the last two. rust-code-analysis publishes no macOS build, so `cargo` builds the pinned release from source. The commands put each analyzer under `.quality-tools/` and put that folder on `PATH` for the shell that runs them:

```bash
{mac_installation}
```

From the product checkout, run:

```bash
python3 tools/code_quality.pyz --config code-quality.json --output artifacts/code-quality
```

Analysis runs locally without network access after the prerequisites are installed. No KensaiApp checkout or session is required.

Use the product's scope configuration to select language roots, exclusions and production/test classification. Overlapping roots count each source candidate once.

Run the combined command once for all configured languages and roots.

## Choose whether a file over its size budget fails

This product's `code-quality.json` holds a `size_budget` setting with one of two values:

- `"size_budget": "fail"` — a production file or a test file over its size budget fails the measurement, and so does a production file whose size was not measured.
- `"size_budget": "report"` — a production file or a test file over its size budget is listed in the summary and does not fail the measurement.

This product was created with `"size_budget": "fail"`. A `code-quality.json` with no `size_budget` setting, or with any other value, is refused before anything is measured.

A test file has a size budget of its own, and the test patterns in `code-quality.json` decide which files are test files. The summary's Size budget section states each language's production file budget and test file budget, and how a file's lines are counted.

Read the human summary at artifacts/code-quality/summary.md. Use the machine-readable report at artifacts/code-quality/report.json for automated processing.

Exit 0 means the measurement finished and nothing failed it. Function size, complexity, duplication and ShellCheck findings never fail it. A nonzero exit means one of these happened: an analyzer is not installed, a production file or a test file is over its size budget where the setting is `"fail"`, a production file's size was not measured where the setting is `"fail"`, the configuration was refused, an installed version is incompatible, an analysis failed, or the report could not be written. The command prints each reason, and the summary lists the size budget's reasons under Size budget.

Invalid per-file tool output is reported as information. Each affected result names the tool, its version, the source location and the defect. Rejected measurements have no numeric value. Where the setting is `"fail"`, invalid size output for a production file leaves that file's size not measured, and that fails the measurement. Output that cannot be parsed or is incomplete for the run still makes the measurement fail.

## Run the same measurement in CI

The generated CI job installs the pinned prerequisites and runs the same measurement command. The job fails when the command exits nonzero, and it uploads the report either way. For another CI runner, use the installation and measurement commands in these instructions.
