# Implementation notes

The local renderer is the quickest way to try the project. The other components are reference implementations for an independently provisioned private installation. This repository contains no production identifiers, deployment scripts, active schedules or live output.

## Test locally

Use a Linux shell with Python 3.12, standard Unix utilities and DejaVu Sans. From the repository root, install the service dependencies in a virtual environment and run the tests.

```sh
python3 -m pip install -r cloud/service/requirements.txt
sh test.sh
```

The suite uses synthetic station data, fake storage, a simulated power manager and mocked transfers. It covers failed reads, partial writes, stale images, timer retries and backup decisions. It does not validate live IAM permissions or a physical device.

## Optional private installation

Keep a separate private repository for deployment. Provision your own resources and review their costs before enabling any schedules. The example assumes the main branch is named `main`.

- **Cloud service.** Build from `cloud/service`. The HTTP routes rely on Cloud Run IAM. Keep invocation private. Configure separate private storage buckets named by `BUCKET` (archive and health) and `DISPLAY_BUCKET` (display pair). Use a dedicated worker identity. The display bucket should contain only the PNG and manifest. Use simple lowercase bucket names with letters, numbers and hyphens.
- **Timing.** Set `FIRST` to the first UTC analysis epoch, divisible by 21600. The service handles 28 trial cycles and then requires `CONTINUE_AFTER_TRIAL=yes` to continue. An authenticated scheduler can POST to `/tick` beginning 160 minutes after each analysis. The worker checks the target again on subsequent calls. No scheduler is created by this example.
- **Backup.** Only in your own private repository, configure a repository variable named `DISPLAY_BUCKET` and a secret named `YVR_GCS_READER` holding a dedicated read-only storage credential in `ACCESS_ID:SECRET` format. Copy the example workflow to `.github/workflows/weather.yml` for manual use. It uses curl with SigV4 support and can commit an image and manifest to main. It has no timer. The production design can add a separate backup schedule.
- **Optional dispatch.** The service can request a private backup workflow after repeated errors in separate minutes. Configure `BACKUP_REPOSITORY` as `owner/repository` and inject a repository-scoped Actions-write token as `YVR_GH_TOKEN` through a secret manager. Leave the token unset to disable dispatch.
- **Device.** The script in `kindle/` is a reference for compatible devices with the required power manager, shell utilities, curl and eips. The reference script expects four local files under `/mnt/us/extensions/yvr/`. Keep them outside source control. It uses the us-west1 signing region. Changing the deployment can require adapting the client.

| Local file | Single-line value |
| --- | --- |
| `bucket.txt` | Name of the private display bucket |
| `repository.txt` | Owner and private backup repository separated by a slash |
| `kindle.txt` | Separate storage reader credential for this device |
| `github.txt` | Read-only contents token restricted to the private backup |

Keep each reader separate from the writer. Never copy credentials, device directories, raw logs, signed links or generated deployment files into a public checkout. The client checks for an optional empty `test-once` file on startup to test both sources. The device stores credentials locally, so revoke its access if lost.

## Publication rules

The cloud worker publishes the image before the version file. A device that reads during the update can receive a mismatched pair. The client verifies the PNG format and digest, retains the previous image on mismatch, and retries later. The manifest tracks chart time. A publication time or an actual screen refresh time must come from separate logs.
