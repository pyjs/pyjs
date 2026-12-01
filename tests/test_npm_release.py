import base64
import hashlib
import io
import json
import shutil
import subprocess
import tarfile
from http.client import HTTPResponse
from unittest.mock import Mock
from urllib.error import HTTPError
from urllib.request import Request

import pytest
import yaml

from npm.scripts import release, verify_registry
from npm.scripts.generate_packages import NPM_ROOT, TARGETS, write_runtime_package
from npm.scripts.release import (
    launcher_version,
    prepare_artifact,
    validate_versions,
    verified_archive,
)
from npm.tests.smoke_test import assert_serve_help


def test_portable_serve_help_contract_matches_cli(capsys):
    from pyjs.cli import main

    with pytest.raises(SystemExit) as stopped:
        main(["serve", "--help"])
    assert stopped.value.code == 0
    output = capsys.readouterr().out
    assert_serve_help(output)
    assert_serve_help(output.replace(" ", "\n"))
    for missing in ("usage: pyjs serve", "target", "--host", "--port", "--open"):
        with pytest.raises(AssertionError, match="serve interface"):
            assert_serve_help(output.replace(missing, ""))


@pytest.mark.parametrize("by_name", (False, True))
def test_npm_pack_accepts_array_and_named_records(tmp_path, monkeypatch, by_name):
    from npm.tests import smoke_test

    record = {"filename": "example-1.0.0.tgz"}
    data = {"example": record} if by_name else [record]
    monkeypatch.setattr(smoke_test, "run", lambda *args, **kwargs:
                        subprocess.CompletedProcess(args, 0, stdout=json.dumps(data)))
    assert smoke_test.pack(tmp_path / "source", tmp_path) == tmp_path / record["filename"]


def test_npm_pack_rejects_unexpected_package_count(tmp_path, monkeypatch):
    from npm.tests import smoke_test

    monkeypatch.setattr(smoke_test, "run", lambda *args, **kwargs:
                        subprocess.CompletedProcess(args, 0, stdout="[]"))
    with pytest.raises(AssertionError, match="Expected one packed package"):
        smoke_test.pack(tmp_path / "source", tmp_path)


def test_launcher_archive_includes_current_project_license(tmp_path):
    from npm.tests.smoke_test import NPM, pack_launcher

    if shutil.which(NPM) is None:
        pytest.skip("npm is required to inspect the packed launcher")
    assert not (NPM_ROOT / "cli/LICENSE").exists()
    path = pack_launcher(tmp_path)
    with tarfile.open(path) as archive:
        assert archive.extractfile("package/LICENSE").read() == (
            NPM_ROOT.parent / "LICENSE"
        ).read_bytes()
        assert archive.extractfile("package/bin/pyjs.cjs").read() == (
            NPM_ROOT / "cli/bin/pyjs.cjs"
        ).read_bytes()
    assert not (NPM_ROOT / "cli/LICENSE").exists()


@pytest.mark.parametrize("fails", (False, True))
def test_launcher_staging_is_cleaned_after_packing(tmp_path, monkeypatch, fails):
    from npm.tests import smoke_test

    sources = []

    def pack(source, destination):
        sources.append(source)
        assert source != NPM_ROOT / "cli"
        assert (source / "LICENSE").read_bytes() == (NPM_ROOT.parent / "LICENSE").read_bytes()
        assert destination == tmp_path
        if fails:
            raise RuntimeError("pack failed")
        return destination / "launcher.tgz"

    monkeypatch.setattr(smoke_test, "pack", pack)
    if fails:
        with pytest.raises(RuntimeError, match="pack failed"):
            smoke_test.pack_launcher(tmp_path)
    else:
        assert smoke_test.pack_launcher(tmp_path) == tmp_path / "launcher.tgz"
    assert len(sources) == 1
    assert not sources[0].parent.exists()


def write_package(path, name, version, **metadata):
    package = {"name": name, "version": version, **metadata}
    content = json.dumps(package).encode()
    member = tarfile.TarInfo("package/package.json")
    member.size = len(content)
    with tarfile.open(path, "w:gz") as archive:
        archive.addfile(member, io.BytesIO(content))


def test_release_versions_and_tag_agree():
    assert validate_versions() == "0.5.0"
    assert launcher_version() == "0.5.0"
    assert validate_versions("v0.5.0") == "0.5.0"


@pytest.fixture
def launcher_manifest(tmp_path, monkeypatch):
    for directory in ("cli", "runtime"):
        (tmp_path / directory).mkdir()
    shutil.copy2(
        NPM_ROOT / "runtime/package.json.template",
        tmp_path / "runtime/package.json.template",
    )
    manifest = json.loads((NPM_ROOT / "cli/package.json").read_text())
    monkeypatch.setattr(release, "NPM_ROOT", tmp_path)
    return tmp_path / "cli/package.json", manifest


@pytest.mark.parametrize("version", ["0.4.9", "0.6.0", "0.5.1-rc.1", "latest"])
def test_launcher_revision_rejects_non_patch_versions(launcher_manifest, version):
    path, manifest = launcher_manifest
    manifest["version"] = version
    path.write_text(json.dumps(manifest))
    with pytest.raises(RuntimeError, match="must increase the patch version"):
        validate_versions()


def test_full_release_still_requires_matching_tag(launcher_manifest):
    path, manifest = launcher_manifest
    manifest["version"] = "0.5.0"
    path.write_text(json.dumps(manifest))
    assert validate_versions("v0.5.0") == "0.5.0"
    with pytest.raises(RuntimeError, match="does not match v0.5.0"):
        validate_versions("v0.6.0")


def test_launcher_only_patch_does_not_allow_full_release_tag(launcher_manifest):
    path, manifest = launcher_manifest
    manifest["version"] = "0.5.1"
    path.write_text(json.dumps(manifest))
    assert validate_versions() == "0.5.0"
    with pytest.raises(RuntimeError, match="cannot use a full release tag"):
        validate_versions("v0.5.0")


def test_launcher_patch_cannot_change_runtime_versions(launcher_manifest):
    path, manifest = launcher_manifest
    manifest["optionalDependencies"]["@pyjsdev/cli-linux-arm64"] = "0.5.1"
    path.write_text(json.dumps(manifest))
    with pytest.raises(RuntimeError, match="Release versions do not agree"):
        validate_versions()


def test_release_requires_every_runtime_in_launcher(monkeypatch):
    monkeypatch.delitem(TARGETS, "linux-arm64")
    with pytest.raises(
        RuntimeError, match="Launcher optional dependencies must match runtime targets"
    ):
        validate_versions()


@pytest.mark.parametrize("target", TARGETS.values(), ids=lambda target: target.name)
def test_runtime_package_selectors_and_executable(target, tmp_path):
    write_runtime_package(target, tmp_path, validate_versions())
    manifest = json.loads((tmp_path / "package.json").read_text())
    assert manifest == {
        "name": target.package_name,
        "version": "0.5.0",
        "description": f"Portable PyJS runtime for {target.name}",
        "license": "BSD-3-Clause",
        "repository": {
            "type": "git",
            "url": "git+https://github.com/pyjs/pyjs.git",
            "directory": "npm",
        },
        "homepage": "https://github.com/pyjs/pyjs",
        "os": [target.os],
        "cpu": [target.cpu],
        **({"libc": [target.libc]} if target.libc else {}),
        "files": ["python", "LICENSE"],
        "pyjsRuntime": {
            "python": target.python_executable,
            "pythonVersion": target.python_version,
            "pythonBuild": target.python_build,
        },
    }


@pytest.mark.parametrize(
    "platform,arch,glibc,message",
    [
        *[
            (
                target.os, target.cpu, "2.39",
                f"The platform package {target.package_name} is missing. "
                "Reinstall @pyjsdev/cli without omitting optional dependencies.",
            )
            for target in TARGETS.values()
        ],
        *[
            ("linux", arch, None,
             "The PyJS npm prototype does not support Linux musl yet.")
            for arch in ("x64", "arm64")
        ],
        ("linux", "riscv64", "2.39",
         "The PyJS npm prototype does not support linux-riscv64 yet."),
    ],
)
def test_launcher_selects_runtime_or_explains_unsupported_platform(
    platform, arch, glibc, message,
):
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is required to exercise the npm launcher")
    result = subprocess.run(
        [node, "-e", """
const fs = require("node:fs");
const vm = require("node:vm");
const [filename, platform, arch, glibc] = process.argv.slice(1);
const mockedRequire = name => require(name);
mockedRequire.resolve = () => {
  throw Object.assign(new Error("missing"), { code: "MODULE_NOT_FOUND" });
};
vm.runInNewContext(fs.readFileSync(filename, "utf8"), {
  require: mockedRequire,
  console,
  process: {
    platform, arch,
    report: { getReport: () => ({ header: {
      glibcVersionRuntime: JSON.parse(glibc),
    } }) },
    exit: code => { process.exitCode = code; },
  },
});
""", str(NPM_ROOT / "cli/bin/pyjs.cjs"), platform, arch, json.dumps(glibc)],
        capture_output=True, text=True, timeout=10,
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == f"pyjs: {message}\n"


def test_public_workflow_builds_and_gates_every_runtime():
    workflows = NPM_ROOT.parent / ".github/workflows"
    jobs = yaml.safe_load((workflows / "publish.yml").read_text())["jobs"]
    ci = yaml.safe_load((workflows / "ci.yml").read_text())["jobs"]
    builds = {entry["target"]: entry for entry in ci["package"]["strategy"]["matrix"]["include"]}
    assert builds.keys() == TARGETS.keys()
    # A release reuses PR tests/builds and publishes those exact archives. No
    # separate build chain can bypass the test gate or rebuild after testing.
    validation = jobs["validate"]
    assert validation["uses"] == "./.github/workflows/ci.yml"
    assert validation["needs"] == "preflight"
    assert validation["with"] == {"retain-packages": True}
    assert validation["if"] == "github.event_name == 'push' || inputs.target == 'all'"
    assert builds["linux-arm64"]["runner"] == "ubuntu-24.04-arm"
    publication = jobs["publish-runtimes"]
    assert publication["needs"] == ["validate", "validate-native", "assemble"]
    assert jobs["validate-native"]["uses"] == "./.github/workflows/native-platforms.yml"
    assert jobs["validate-native"]["needs"] == "preflight"
    assert jobs["validate-native"]["if"] == validation["if"]
    assert {item["artifact"]: item["package"] for item in publication["strategy"]["matrix"]["include"]} == {
        f"npm-{target}": TARGETS[target].package_name for target in builds}
    assert "validate" in jobs["publish-launcher"]["needs"]
    assert "validate-native" in jobs["publish-launcher"]["needs"]
    verify = jobs["verify-runtimes"]
    assert verify["needs"] == "publish-runtimes"
    assert verify["strategy"]["matrix"] == publication["strategy"]["matrix"]
    assert "verify-runtimes" in jobs["publish-launcher"]["needs"]
    assert jobs["verify-launcher"]["needs"] == "publish-launcher"
    assert verify["uses"] == jobs["verify-launcher"]["uses"] == "./.github/workflows/verify-npm.yml"
    verifier = yaml.safe_load((workflows / "verify-npm.yml").read_text())
    assert verifier["permissions"] == {"contents": "read"}
    assert "environment" not in verifier["jobs"]["verify"]
    assert jobs["build-single"]["needs"] == "preflight"
    assert jobs["build-single"]["with"]["include-launcher"] is True
    assert jobs["publish-runtimes"]["if"] == "github.event_name == 'push'"
    assert jobs["publish-launcher"]["if"] == "github.event_name == 'push'"
    for name in ("publish-runtimes", "publish-launcher"):
        assert jobs[name]["environment"] == "npm"
        assert jobs[name]["permissions"] == {"contents": "read", "id-token": "write"}


@pytest.mark.parametrize("case", [
    "propagation", "not-indexed", "interrupted", "wrong-integrity", "wrong-bytes", "missing", "forbidden",
])
def test_registry_checks_public_metadata_and_tarball(tmp_path, monkeypatch, case):
    name = "@pyjsdev/cli-linux-arm64"
    version = "1.2.3"
    archive = tmp_path / "local.tgz"
    write_package(archive, name, version)
    blob = archive.read_bytes()
    digest = base64.b64encode(hashlib.sha512(blob).digest()).decode()
    root = f"https://registry.npmjs.org/{name}"
    metadata_url = "https://registry.npmjs.org/@pyjsdev%2fcli-linux-arm64"
    tarball = f"{root}/-/cli-linux-arm64-{version}.tgz"
    metadata = {
        "name": name, "version": version, "dist": {
            "tarball": tarball,
            "integrity": "sha512-" + ("incorrect" if case == "wrong-integrity" else digest),
        },
    }
    requests = []

    def get(url, *, timeout):
        if isinstance(url, Request):
            assert url.get_header("Accept").startswith("application/vnd.npm.install-v1+json")
            url = url.full_url
        requests.append(url)
        if (case in ("missing", "forbidden")
                or case == "propagation" and len(requests) in (1, 3)):
            raise HTTPError(url, 403 if case == "forbidden" else 404, "unavailable", {}, None)
        versions = {} if case == "not-indexed" and len(requests) == 1 else {version: metadata}
        body = {metadata_url: json.dumps({"versions": versions}).encode(),
                tarball: b"other" if case == "wrong-bytes" else blob}[url]
        header = f"HTTP/1.1 200 OK\r\nContent-Length: {len(body)}\r\n\r\n".encode()
        if case == "interrupted" and requests == [metadata_url, tarball]:
            body = body[:len(body) // 2]
        socket = Mock()
        socket.makefile.return_value = io.BytesIO(header + body)
        response = HTTPResponse(socket)
        response.begin()
        return response

    monkeypatch.setattr(verify_registry, "urlopen", get)
    if case == "propagation":
        verify_registry.verify_registry(archive, attempts=3, interval=0)
        assert requests == [metadata_url, metadata_url, tarball, metadata_url, tarball]
    elif case == "interrupted":
        verify_registry.verify_registry(archive, attempts=2, interval=0)
        assert requests == [metadata_url, tarball] * 2
    elif case == "not-indexed":
        verify_registry.verify_registry(archive, attempts=2, interval=0)
        assert requests == [metadata_url, metadata_url, tarball]
    elif case == "missing":
        with pytest.raises(RuntimeError, match="verification exhausted"):
            verify_registry.verify_registry(archive, attempts=3, interval=0)
        assert requests == [metadata_url] * 3
    elif case == "forbidden":
        with pytest.raises(HTTPError, match="403"):
            verify_registry.verify_registry(archive, attempts=3, interval=0)
        assert requests == [metadata_url]
    else:
        with pytest.raises(ValueError, match="metadata differs|checksum mismatch"):
            verify_registry.verify_registry(archive, attempts=3, interval=0)
        assert requests == ([metadata_url] if case == "wrong-integrity" else [metadata_url, tarball])


def test_shared_runtime_build_checks_python_packages_and_can_avoid_pr_archives():
    workflow = yaml.safe_load((NPM_ROOT.parent / ".github/workflows/build-runtime.yml").read_text())
    assert workflow[True]["workflow_call"]["inputs"]["retain-artifact"]["default"] is True
    steps = workflow["jobs"]["build"]["steps"]
    assert any(step.get("run") == "python scripts/check_distributions.py --out-dir dist/python" for step in steps)
    python_upload = next(step for step in steps if step.get("name") == "Upload tested Python distributions")
    assert python_upload["if"] == "inputs.retain-artifact && inputs.target == 'linux-x64'"
    assert python_upload["with"]["name"] == "python-dist"
    for name in ("Prepare release artifact", "Upload release artifact"):
        assert next(step for step in steps if step.get("name") == name)["if"] == "inputs.retain-artifact"
    checkout = next(step for step in steps if step.get("uses", "").startswith("actions/checkout@"))
    assert checkout["with"]["persist-credentials"] is False


@pytest.mark.parametrize("include_launcher", [False, True])
def test_arm64_artifact_verifies_checksum(tmp_path, include_launcher, monkeypatch, capsys):
    packages = tmp_path / "packages"
    packages.mkdir()
    target = TARGETS["linux-arm64"]
    write_runtime_package(target, tmp_path, validate_versions())
    metadata = json.loads((tmp_path / "package.json").read_text())
    write_package(packages / "runtime.tgz", **metadata)
    write_package(packages / "cli.tgz", "@pyjsdev/cli", launcher_version())
    destination = tmp_path / "artifact"

    prepare_artifact(
        "linux-arm64", packages, destination, include_launcher=include_launcher,
    )

    manifest = json.loads((destination / "manifest.json").read_text())
    if include_launcher:
        assert verified_archive(destination, "@pyjsdev/cli") == destination / "cli.tgz"
        launcher = manifest["packages"].pop(0)
        assert launcher["name"] == "@pyjsdev/cli"
        assert launcher["version"] == launcher_version()
    assert manifest == {
        "schema": 1,
        "target": "linux-arm64",
        "version": "0.5.0",
        "packages": [{
            "cpu": ["arm64"],
            "file": "runtime.tgz",
            "libc": ["glibc"],
            "name": target.package_name,
            "os": ["linux"],
            "pyjsRuntime": metadata["pyjsRuntime"],
            "sha256": manifest["packages"][0]["sha256"],
            "version": "0.5.0",
        }],
    }
    assert (destination / "cli.tgz").exists() is include_launcher
    assert verified_archive(destination, target.package_name) == destination / "runtime.tgz"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("sys.argv", ["release.py", "archive", "artifact", target.package_name])
    release.main()
    assert capsys.readouterr().out == str(destination / "runtime.tgz") + "\n"
    (destination / "runtime.tgz").write_bytes(b"corrupt")
    with pytest.raises(RuntimeError, match="Checksum failed for runtime.tgz"):
        verified_archive(destination, target.package_name)


def test_release_artifact_records_and_verifies_package_metadata(tmp_path):
    packages = tmp_path / "packages"
    packages.mkdir()
    write_package(
        packages / "runtime.tgz",
        "@pyjsdev/cli-linux-x64",
        "0.5.0",
        os=["linux"],
        cpu=["x64"],
        libc=["glibc"],
        pyjsRuntime={"pythonVersion": "3.14.7"},
    )
    write_package(packages / "cli.tgz", "@pyjsdev/cli", launcher_version())
    write_package(packages / "stale-cli.tgz", "@pyjsdev/cli", "0.3.0")
    destination = tmp_path / "artifact"

    prepare_artifact("linux-x64", packages, destination)

    manifest = json.loads((destination / "manifest.json").read_text())
    assert manifest == {
        "packages": [
            {
                "cpu": None,
                "file": "cli.tgz",
                "libc": None,
                "name": "@pyjsdev/cli",
                "os": None,
                "pyjsRuntime": None,
                "sha256": manifest["packages"][0]["sha256"],
                "version": launcher_version(),
            },
            {
                "cpu": ["x64"],
                "file": "runtime.tgz",
                "libc": ["glibc"],
                "name": "@pyjsdev/cli-linux-x64",
                "os": ["linux"],
                "pyjsRuntime": {"pythonVersion": "3.14.7"},
                "sha256": manifest["packages"][1]["sha256"],
                "version": "0.5.0",
            },
        ],
        "schema": 1,
        "target": "linux-x64",
        "version": "0.5.0",
    }
    assert verified_archive(destination, "@pyjsdev/cli") == destination / "cli.tgz"
    assert verified_archive(
        destination,
        "@pyjsdev/cli-linux-x64",
    ) == destination / "runtime.tgz"
    assert (destination / "SHA256SUMS").read_text().splitlines() == [
        f'{manifest["packages"][0]["sha256"]}  cli.tgz',
        f'{manifest["packages"][1]["sha256"]}  runtime.tgz',
    ]

    (destination / "runtime.tgz").write_bytes(b"corrupt")
    with pytest.raises(RuntimeError, match="Checksum failed for runtime.tgz"):
        verified_archive(destination, "@pyjsdev/cli-linux-x64")
