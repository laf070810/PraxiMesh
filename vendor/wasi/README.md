# WASI SDK 24 runtime notices

`LICENSES.txt` preserves the licensing documents from the exact wasi-libc and
LLVM compiler-rt source commits used by the pinned WASI SDK 24 release.
`sources.json` records their immutable upstream URLs and SHA-256 digests, plus
the combined notice digest. The SDK binary archive omitted these
notices, so the build copies the combined file into the interpreter bundle
alongside CPython's own LICENSE.

Python packages in the worker image keep their distribution metadata and
licenses. See [project licensing](../../LICENSES.md) for the status of the
PraxiMesh code and the review needed before redistribution.
