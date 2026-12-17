# cloud-camera

Python package for controlling the cloud camera (a gphoto2-compatible DSLR)
and running it as an [OCS](https://ocs.readthedocs.io) agent.

## Layout

- `src/cloud_camera/camera.py` – `CloudCamera` class and helpers wrapping gphoto2
- `src/cloud_camera/agent.py` – `CloudCameraAgent` OCS agent
- `src/cloud_camera/plugin.py` – OCS plugin definition (`ocs.plugins` entry point)
- `scripts/` – standalone scripts for taking photos, tests, and maintenance

## Installation

```bash
pip install .
```

## Running the OCS agent

Installing the package registers it as an OCS plugin, so the agent can be
launched with `ocs-agent-cli`. Add an instance to your site config file:

```yaml
{'agent-class': 'CloudCameraAgent',
 'instance-id': 'cloud-camera',
 'arguments': ['--save-dir', '/path/to/photos',
               '--db-path', '/path/to/suprsync.db',
               '--archive-name', 'images',
               '--mode', 'acq']},
```

With `--mode acq` (the default) the agent starts `take_photos_off_sun` with
its default parameters as soon as it connects. Use `--mode idle` to start
without taking photos and launch the process from a client instead.

and start it with:

```bash
ocs-agent-cli --instance-id cloud-camera
```

## Scripts

The scripts in `scripts/` import from the installed package, e.g.

```bash
python scripts/take_photos.py --n 5 --wait 10 --shutter-speed 1/500
```
