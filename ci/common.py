"""Shared local-CI snapshot, digest and OCI inspection helpers."""
import gzip
import hashlib
import json
from pathlib import Path, PurePosixPath
import tarfile


def require(value, message):
    if not value:
        raise RuntimeError(message)


def digest(path):
    result = hashlib.sha256()
    with Path(path).open("rb") as content:
        for chunk in iter(lambda: content.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")


def tool_paths():
    lock = json.loads(Path(__file__).with_name("tools.lock.json").read_text())
    root = Path.home() / ".cache/forge-lab/ci-tools"
    tools = {}
    for item in lock["artifacts"]:
        target = root / item["version"] / item["name"]
        receipt = target.with_suffix(".receipt.json")
        require(target.is_file() and receipt.is_file(), "Install CI tools first: python3 ci/install-tools.py")
        saved = json.loads(receipt.read_text())
        require(saved.get("archive_sha256") == item["sha256"] and saved.get("binary_sha256") == digest(target), "Installed tool digest changed: " + item["name"])
        tools[item["name"]] = str(target)
    return tools


def safe_file(root, name):
    relative = PurePosixPath(name)
    require(not relative.is_absolute() and relative.parts and all(p not in (".", "..") for p in relative.parts), "Unsafe artifact path")
    candidate = Path(root).joinpath(*relative.parts)
    require(candidate.is_file() and not candidate.is_symlink() and candidate.resolve().is_relative_to(Path(root).resolve()), "Missing or unsafe artifact: " + name)
    return candidate


def snapshot(root, destination, bundle):
    selected = ["Dockerfile", ".dockerignore", ".npmrc", "go.mod", "go.sum", "package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "cmd", "internal", "apps", "deploy", "infra", "scripts", "experiments", "api", "ci", "policies", "docs", "README.md", ".github", ".gitattributes", ".gitignore"]
    blocked = {"node_modules", "dist", "coverage", ".git", "__pycache__", ".forge-local", "test-results", "playwright-report"}
    files = {}
    for name in selected:
        entry = root / name
        if not entry.exists():
            continue
        for file in ([entry] if entry.is_file() else sorted(entry.rglob("*"))):
            relative = file.relative_to(root)
            if any(p in blocked or p.startswith(".env") for p in relative.parts):
                continue
            if not file.is_file() or file.is_symlink() or file.suffix in {".key", ".pem", ".p12", ".pfx", ".tsbuildinfo", ".log", ".exe", ".pyc"}:
                continue
            require(file.stat().st_size <= 8 * 1024 * 1024, "Unexpectedly large source file")
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            # Hash the copied bytes, so later source edits cannot alter this run.
            target.write_bytes(file.read_bytes())
            target.chmod(0o644)
            files[relative.as_posix()] = digest(target)
    require(files and len(files) < 5000, "Unexpected source snapshot")
    source_digest = hashlib.sha256(canonical(files)).hexdigest()
    write_json(bundle / "source-manifest.json", {"sha256": source_digest, "files": files})
    with (bundle / "source.tar.gz").open("wb") as output:
        with gzip.GzipFile(fileobj=output, mode="wb", mtime=0) as compressed:
            with tarfile.open(fileobj=compressed, mode="w|") as archive:
                for name in sorted(files):
                    info = archive.gettarinfo(str(destination / name), arcname=name)
                    info.mode, info.uid, info.gid, info.uname, info.gname, info.mtime = 0o644, 0, 0, "", "", 0
                    with (destination / name).open("rb") as content:
                        archive.addfile(info, content)
    return source_digest


def inspect_oci(path):
    """Check descriptor hashes and expose per-platform images/provenance."""
    with tarfile.open(path, "r:*") as archive:
        names = [member.name for member in archive.getmembers()]
        require(len(names) == len(set(names)), "Duplicate OCI members")

        def read(name):
            member = archive.getmember(name)
            require(member.isfile() and member.size < 256 * 1024 * 1024, "Unexpected OCI member")
            return archive.extractfile(member).read()

        def blob(descriptor):
            value = descriptor["digest"]
            require(value.startswith("sha256:") and len(value) == 71, "Expected SHA256 OCI descriptor")
            data = read("blobs/sha256/" + value[7:])
            require(len(data) == descriptor["size"] and hashlib.sha256(data).hexdigest() == value[7:], "OCI blob digest mismatch")
            return data

        index = json.loads(read("index.json"))
        images, statements = {}, []

        def walk(descriptors):
            for descriptor in descriptors:
                manifest = json.loads(blob(descriptor))
                if "manifests" in manifest:
                    walk(manifest["manifests"])
                    continue
                configuration = json.loads(blob(manifest["config"]))
                layers = manifest.get("layers", [])
                is_attestation = descriptor.get("annotations", {}).get("vnd.docker.reference.type") == "attestation-manifest" or manifest.get("artifactType") == "application/vnd.docker.attestation.manifest.v1+json"
                for layer in layers:
                    data = blob(layer)
                    if layer.get("mediaType") == "application/vnd.in-toto+json":
                        statements.append(json.loads(data))
                if not is_attestation and configuration.get("os") == "linux" and configuration.get("architecture") in ("amd64", "arm64"):
                    platform = "linux/" + configuration["architecture"]
                    require(platform not in images, "Duplicate platform image")
                    images[platform] = {"digest": descriptor["digest"], "user": configuration.get("config", {}).get("User"), "entrypoint": configuration.get("config", {}).get("Entrypoint")}

        walk(index["manifests"])
        require(set(images) == {"linux/amd64", "linux/arm64"}, "Both application architectures are required")
        for image in images.values():
            image["provenance"] = any(s.get("predicateType") in ("https://slsa.dev/provenance/v0.2", "https://slsa.dev/provenance/v1") and any(subject.get("digest", {}).get("sha256") == image["digest"][7:] for subject in s.get("subject", [])) for s in statements)
        return images


def oci_identity(path, platform):
    """Bind a containerd image index to its native manifest/config/layers."""
    images = inspect_oci(path)
    require(platform in images, "Native platform is missing from the OCI archive")
    with tarfile.open(path, "r:*") as archive:
        index = json.load(archive.extractfile("index.json"))
        require(len(index["manifests"]) == 1, "Expected exactly one named multi-platform OCI index")
        descriptor = index["manifests"][0]
        require(descriptor["mediaType"] == "application/vnd.oci.image.index.v1+json", "Expected a multi-platform image index")
        manifest = json.load(archive.extractfile("blobs/sha256/" + images[platform]["digest"][7:]))
        configuration = json.load(archive.extractfile("blobs/sha256/" + manifest["config"]["digest"][7:]))
    return {"index": descriptor["digest"], "manifest": images[platform]["digest"], "config": manifest["config"]["digest"], "architecture": configuration["architecture"], "os": configuration["os"], "user": configuration["config"].get("User"), "entrypoint": configuration["config"].get("Entrypoint"), "diff_ids": configuration["rootfs"]["diff_ids"]}


def verify_loaded_image(image, expected):
    # Docker's containerd store exposes the named OCI index as .Id; this is
    # distinct from both the native platform manifest and its config digest.
    require(image.get("Id") == expected["index"] and image.get("Descriptor", {}).get("digest") == expected["index"], "Loaded Docker image index differs from the verified archive")
    require(image.get("Architecture") == expected["architecture"] and image.get("Os") == expected["os"], "Loaded Docker image platform differs from the verified archive")
    require(image.get("Config", {}).get("User") == expected["user"] and image.get("Config", {}).get("Entrypoint") == expected["entrypoint"], "Loaded Docker image runtime configuration differs from the verified archive")
    require(image.get("RootFS", {}).get("Layers") == expected["diff_ids"], "Loaded Docker image layers differ from the verified native config")
