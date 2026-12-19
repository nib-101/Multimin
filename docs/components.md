# Component inventory for candidate review

The [MIT license](../LICENSE) covers Multimin. The container includes third-party code with separate terms. Review the actual inventory for each platform and revision before redistributing an image.

| Component | Where to check |
| --- | --- |
| Python | The pinned base in [Dockerfile](../Dockerfile) and the runtime file `/usr/local/lib/python3.14/LICENSE.txt` |
| Python packages | [Pinned wheel hashes](../requirements.lock), installed package metadata and license files under `/usr/local/lib/python3.14/site-packages` |
| Alpine libraries and trust store | Runtime package names, source package origins, versions and license expressions in `/lib/apk/db/installed` |
| Browser and integration fixtures | [Browser lockfile](../tests/browser/package-lock.json) and [Webmin fixture](../tests/lab/build.sh). These run outside the dashboard image. |

The [candidate workflow](../RELEASE.md#private-candidate-rehearsal) generates a CycloneDX inventory for each verified image. Compare the resolved packages across platforms. The Alpine packages are resolved at build time and may change between builds. Review bundled native dependencies inside wheels as well as the operating system packages.

Before binary distribution, collect the applicable copyright notices, license texts and any required corresponding source for the exact packages shipped. Check the trust store, compression libraries, OpenSSL and bundled native code explicitly. An inventory alone does not complete this review.
