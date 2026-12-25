# Pre-release checks

Keep work private until the maintainer has reviewed the exact candidate and approved publication.

1. Confirm the MIT copyright notice and choose a public Git author identity. Review third-party license obligations, project naming, icon provenance and the independent-project disclaimer. Check the release file list after adding any legal files.
2. Independent human review is deferred. Disclose that limitation in the README and release notes. Track unresolved risks and retest the agreed fixes. Do not send private operational files.
3. Run the verification workflow on Linux AMD64 and ARM64. Check the browser and Webmin fixture logs. Rehearse an encrypted backup, key rotation and restore with synthetic credentials. Document the exact revision, dependencies and image digests. Review all scanner findings and refresh stale pins before release.
4. From a clean checkout run `python3 tools/export.py ../candidate` into a new directory. Compare its contents against the approved list and scan it for secrets. Review author names, internal addresses, images and metadata manually. The export contains no private Git history. Initialize separate public history with the chosen identity only after approval.
5. Configure private vulnerability reporting and notifications in the destination repository and verify the reporting path before announcing the beta. Check that the supported versions in SECURITY.md match the release. If no private path exists, defer the announcement.
6. Publish only the reviewed files and tested images after explicit approval. Keep release tags immutable and document rollback. Never use production data for screenshots or examples.

## Version and setup checks

- Match `releases.VERSION` to the release tag without the leading v. Keep the Docker image build label and use `MULTIMIN_BUILD=source` or `private` for locally built deployments.
- Include the loopback-only wizard service in the matching Compose starter. Preserve writable credentials only on the temporary setup service. Update the published quick start, starter instructions and README test together once the matching image is available.
- Run `bash tests/browser/wizard.sh multimin-test-app` on a disposable Linux Docker host with port 8787 free. It creates and removes a unique temporary Compose project.

## Local verification

Run from the repository root on a disposable Linux Docker host with the Compose plugin, Python 3, Bash and curl.

```sh
bash tests/verify.sh
bash tests/browser/run.sh
bash tests/lab/build.sh
python3 tests/lab/run.py
```

The first script builds the image, tests it with networking disabled and checks the final system and Python packages and secrets with Trivy. High and critical findings fail the check. A separate isolated runtime check runs the packaged backup CLI and the production Gunicorn command with a due scan against a synthetic offline target. Confirm the proxy override removes host ports. Run the [pre-stop check](docs/guide.md#before-stopping-or-upgrading) before replacing a running deployment. The browser runner downloads locked dependencies before starting an isolated synthetic login fixture. The lab downloads the Webmin package and checks its hash. It installs only fixture packages, simulates reboot and checks certificate replacement, file permissions and rollback. The workflow has read-only repository permissions and no publishing step.

## Beta.2 upgrade rehearsal

After building the candidate with `bash tests/verify.sh`, download the published beta.2 image by digest. The test runs without network access, creates synthetic state with beta.2, and removes its disposable Docker volumes on exit.

```sh
docker pull nib101/multimin@sha256:330082617a2a125f37619ad81b3ab97cd599e38abb1d54e0f5e576370884064b
python3 tests/upgrade.py multimin-test-app
```

Check sign-in with a one-time recovery code, certificate pins, encrypted credentials, notification preferences and Activity. The rehearsal also restores the old archive with both versions and compares a fresh candidate backup after restoring it into empty volumes.

## Private candidate rehearsal

On the private repository's main branch, manually run **Verify Multimin** with **Retain verified images for private review** enabled. Each native runner packages its tested image after the Webmin checks. Download both artifacts within seven days. Reject the pair if either job fails. This workflow has no registry credentials or publishing step.

In each extracted directory run `sha256sum -c SHA256SUMS` and check the revision and platform in `build.txt` against the reviewed commit and runner. The checksums detect transfer errors. Confirm the source of each artifact independently in the authenticated workflow run. Review the CycloneDX inventory and applicable redistribution notices before distributing binaries. Keep the image ID separate from the registry manifest digest, which is only available after staging in a registry.

For local rehearsal, run `bash tools/candidate.sh multimin-test-app /absolute/new/directory` from the clean checkout used to build and test the image. Use a disposable Docker host to load the archive with `docker load -i image.tar.gz`. Check the loaded ID against `build.txt` before tagging it locally. Never overwrite an existing release tag.

## Published installation example

Keep the installation sections in README.md and [the Docker Hub description](docs/docker-hub.md) in sync. Before publication, run `bash tests/verify.sh` followed by `MULTIMIN_TEST_CANDIDATE=1 python3 tests/quickstart.py`. This checks both documentation copies against the version in releases.py and substitutes the locally built image for the disposable test. Private CI uses this mode. After publication, verify the published tag on both architectures. On a disposable Docker host with port 8787 available, run `python3 tests/quickstart.py`. This checks the public example separately from the candidate image, creates temporary admin credentials, signs in, recreates the container and signs in again. It removes the temporary project and its volumes. After publishing documentation, compare the live Docker Hub description with docs/docker-hub.md. CI checks the repository copies only.
