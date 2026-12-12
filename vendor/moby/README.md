# Moby seccomp profile

The [local profile](seccomp-default.json) and [Apache-2.0 license](LICENSE)
come from `seccomp/default.json` and the license file in
[moby/profiles commit 6fe7deb1b9fb7c0397a4593480d7d22b9ee8caef](https://github.com/moby/profiles/tree/6fe7deb1b9fb7c0397a4593480d7d22b9ee8caef).

The profile SHA-256 is `6416b47770785a41ac59073cdc77d9fe98517df2799dc83ef207e622de3053f6`.
The build keeps the upstream file intact. For the trusted outer container
that runs runsc, `judge/container_runtime_service.py` adds seven system calls
for namespaces and filesystem operations. This profile applies only to that
container. Learner code runs in a separate sandbox.
