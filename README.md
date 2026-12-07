# Optogenetics and Fiber Photometry System Configuration

For OptoFip photometry data acquisition, optogenetic stimulation, and hardware control.
This draft follows the organization of [Aind.Physiology.Fip](https://github.com/AllenNeuralDynamics/Aind.Physiology.Fip).

## Overview

OptoFip combines Frame-projected Independent Photometry (FIP) with an optogenetic
stimulation laser. Two rigs are involved: **GreenRig** and **RedRig**.
Unlike the Fip system's three excitation sources and two emission channels,
each OptoFip rig uses **two excitation sources, one emission channel, and one
stimulation laser**. Triggering remains **Teensy-based**, not cuTTLfish-based.

For background, see the [AIND Fiber Photometry Platform](https://www.allenneuraldynamics.org/platforms/fiber-photometry).

## Optical configuration and signal detection

| Rig | Photometry excitation sources | Emission channels | Stimulation sources | Trigger controller |
|-----|-------------------------------|-------------------|---------------------|--------------------|
| GreenRig | 2 | 1 (green) | 1 laser | Teensy |
| RedRig | 2 | 1 (red) | 1 laser | Teensy |

The two excitation sources share the rig's single emission detection path.
Exact excitation/emission wavelengths, laser wavelengths and powers, camera
identifiers, Teensy models, serial ports, and pin assignments must be documented
for each rig before acquisition. These values are not yet defined in this repository.

## Temporal multiplexing

Teensy firmware will synchronize excitation and camera triggers. Stimulation
timing must be coordinated with photometry acquisition to control optical
artifacts. Rig-specific timing and laser interlocks must be verified on the
hardware; the Fip cuTTLfish timing parameters are not applicable here.

## Repository organization

```text
.bonsai/                    Pinned Bonsai environment and standalone setup
scripts/deploy.ps1          Combined Python/Bonsai deployment
deploy.cmd                  One-click Windows deployment entry point
pyproject.toml              Python project and dependency metadata
uv.lock                     Reproducible Python dependency resolution
src/
  bonsai-workflow/
    main.bonsai             Entry-point workflow (currently Hello World only)
  python/aind_physiology_optofip/
                            Acquisition GUI and metadata code (in progress)
config.yaml                 Rig settings for the GUI (COM ports, modes, device names)
templates/                  Instrument JSON per rig (newest modification_date is used)
scripts/                    Python scripts that generate the instrument templates
tests/                      pytest tests
  teensy/                   Teensy firmware/sketches (reserved)
```

Keep workflow extensions alongside workflows in `src/bonsai-workflow/Extensions`
when needed. Python acquisition/configuration code and Teensy firmware have not
yet been added. Deployment creates software environments; it does not flash
Teensy firmware or configure either rig.

## Using the acquisition system

### Prerequisites

Install these once on each Windows acquisition PC:

* Windows 10 or 11 with PowerShell and [.NET Framework 4.8](https://dotnet.microsoft.com/download/dotnet-framework/net48).
* [uv](https://docs.astral.sh/uv/getting-started/installation/) on `PATH` to manage
  Python (Python 3.11 or newer; uv can provision an interpreter).
* Internet access to download Bonsai and restore packages from NuGet.
* [Git for Windows](https://gitforwindows.org/) and
  [Visual Studio Code](https://code.visualstudio.com/) (recommended).
* Camera drivers/SDK compatible with the cameras and Bonsai camera packages
  selected for each rig (for FLIR cameras, the corresponding Spinnaker SDK).
* [Arduino IDE with Teensy support](https://www.pjrc.com/teensy/td_download.html)
  for compiling/uploading firmware, plus USB serial access to each Teensy.

Additional native drivers and redistributables depend on the acquisition
packages and hardware added later. Follow local laser safety procedures before
connecting or enabling stimulation hardware.

### Installation steps

1. Clone this repository.
2. Double-click `deploy.cmd` at the repository root, or run:

   ```powershell
   .\deploy.cmd
   ```

   This synchronizes `.venv` with `uv.lock`, downloads the pinned stable
   **Bonsai 2.9.3** bootstrapper, verifies its checksum, and restores Bonsai packages.
   It can be re-run without deleting the Python environment.
3. For Bonsai-only deployment, double-click `.bonsai/setup.cmd`, or run:

   ```powershell
   .\.bonsai\setup.cmd
   ```

   For Python-only setup, run `uv sync --locked` at the repository root.

Both Windows entry points resolve paths relative to their own location, so they
also work when called from another directory or a checkout path containing spaces.

### Running manually

Open `.bonsai/Bonsai.exe`, then open `src/bonsai-workflow/main.bonsai`.
The supplied workflow is only a smoke-test placeholder; it does **not** acquire
photometry data, control a Teensy, or enable a laser.

### Running via CLI

From the repository root:

```powershell
& ".\.bonsai\Bonsai.exe" ".\src\bonsai-workflow\main.bonsai"
```

See the [Bonsai CLI documentation](https://bonsai-rx.org/docs/articles/cli.html)
for `--start` and `--no-editor`. GreenRig/RedRig configuration inputs and
acquisition controls will be documented when the real workflow is implemented.

## Contributors

Start the acquisition GUI with `uv run optofip`.

Check the configuration and instrument templates with `uv run optofip-check`,
and run the tests with `uv run pytest`.

Use `uv add <package>` to add Python dependencies and commit both
`pyproject.toml` and `uv.lock`. Run Python scripts with
`uv run python src/python/<script>.py` from the repository root.

Use the Bonsai Package Manager to add acquisition packages and commit the
updated `.bonsai/Bonsai.config`. When upgrading Bonsai itself, also update the
release version and archive checksum in `.bonsai/setup.ps1`.
Generated executables, packages, environments, and local data are ignored by
Git. No automated lint or test suite exists yet.