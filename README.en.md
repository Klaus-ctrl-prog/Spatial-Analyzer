# Spatial Analyzer

### [Get the source code](https://github.com/Klaus-ctrl-prog/Spatial-Analyzer/archive/refs/heads/main.zip) · Python 3.12 or later

In the extracted project folder, use a virtual environment and run `python -m pip install .`. No packaged app is available.

[Deutsch](README.md) · [Manual and test history](HANDBUCH.md) · [Specification](docs/SPECIFICATION.md)

Spatial Analyzer compares bass across listening positions. It shows which seats might benefit from a correction and which could get worse.

Independent project with no affiliation to Room EQ Wizard (REW).

## Limits

A result for one seat may fail at another. Missing calibration or uncertain timing can limit the analysis. Check any recommendation before applying it to hardware.

## Start in three steps

1. Extract the source and open a terminal next to `pyproject.toml`. Use Python 3.12 or later in a virtual environment.
2. Install the local package with `python -m pip install .`
3. Run `python -m spatial_analyzer --help` for help. This does not start a measurement. See the [manual](HANDBUCH.md) for data requirements and options.

## Test status

The command list opened offline. The archive import was tested with synthetic measurements from REW. A full session on physical equipment followed by a repeat measurement is pending.

## Workflow

![REW data – Multiple listening positions. Compare bass – Deviation at each seat. Review results – HTML, CSV and JSON](docs/start-en.svg)

## Further reading

The [2027 roadmap](docs/ROADMAP_2027.md) covers window metadata (Issue #4), threshold calibration (Issue #5) and measurement file validation (Issue #7). The [German manual](HANDBUCH.md) includes the project history.

[Report a bug](https://github.com/Klaus-ctrl-prog/Spatial-Analyzer/issues) · [Report a security issue privately](SECURITY.md)
