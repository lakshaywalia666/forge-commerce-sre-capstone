#!/usr/bin/env python3
"""Operations for the dedicated Mac container profile. Never prints secrets.
Only the initial staging clone may be reset for native -> container migration.
Once marked primary, no automatic fallback to the stale native database occurs.
"""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path("/etc/forge/containers")
SETTINGS = ROOT / "settings.json"
VOLUME = "forge-runtime-pgdata"
ENV = dict(os.environ, COMPOSE_MENU="false")
MONITORING_BUDGETS = {
    'collector': (192 * 1024 * 1024, 500_000_000),
    'prometheus': (384 * 1024 * 1024, 500_000_000),
    'tempo': (512 * 1024 * 1024, 500_000_000),
    'grafana': (768 * 1024 * 1024, 1_000_000_000),
}


def monitoring_budget_matches(service, host_config):
    return (host_config['Memory'], host_config['NanoCpus']) == MONITORING_BUDGETS[service]


def run(args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, env=ENV, **kwargs)


def read(args):
    return subprocess.check_output([str(a) for a in args], text=True, env=ENV)


def compose(*args, **kwargs):
    files=["-f",ROOT / "compose.yaml"]
    if SETTINGS.exists() and config().get("telemetry_enabled"):
        files += ["-f",Path('/etc/forge/observability/compose.yaml')]
    return run(["docker", "compose", "--ansi", "never", "--env-file", ROOT / "stack.env", *files, "-p", "forge-runtime", *args], **kwargs)


def config():
    return json.loads(SETTINGS.read_text())


def job_secrets():
    import broker_config
    folder = ROOT / "secrets"
    if any((folder / n).exists() for n in ("jobs_password", "jobs_url", "relay_url", "worker_url")):
        raise RuntimeError("Jobs files already exist; preserve them and inspect the interrupted upgrade.")
    password = secrets.token_hex(32)
    for name,value in {"jobs_password":password,"jobs_url":f"postgresql://forge_jobs:{password}@db:5432/forge_commerce?sslmode=disable"}.items():
        with open(folder / name,"x",opener=lambda p,flags:os.open(p,flags,0o400)) as output:
            output.write(value+"\n")
        os.chown(folder / name,10001,10001)
    broker_config.generate(folder)


def consumers():
    return ["api", "relay", "worker"] if config().get("payments_enabled") else ["api"]


def resume():
    compose("up", "-d", "--wait", "--wait-timeout", "180", *consumers())


def save(data):
    import grp
    gid = grp.getgrnam("forge-ops").gr_gid
    temp = ROOT / ".settings-next"
    temp.write_text(json.dumps(data, indent=2) + "\n")
    temp.chmod(0o640)
    os.chown(temp, 0, gid)
    temp.replace(SETTINGS)
    env = f"FORGE_IMAGE={data['image']}\nFORGE_TEST_IMAGE={data['test_image']}\nFORGE_PORT={data['port']}\nFORGE_VOLUME={VOLUME}\nFORGE_SECRET_DIR={ROOT / 'secrets'}\n"
    env += "FORGE_OBS_DIR=/etc/forge/observability\nFORGE_TELEMETRY_ENDPOINT=" + ("http://collector:4318" if data.get("telemetry_enabled") else "") + "\n"
    if data.get("public_origin"):
        env += "COMMERCE_PUBLIC_ORIGIN=" + data["public_origin"] + "\n"
    temp = ROOT / ".env-next"
    temp.write_text(env)
    temp.chmod(0o640)
    os.chown(temp, 0, gid)
    temp.replace(ROOT / "stack.env")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)
    print("PASS:", message, flush=True)


def image_id(reference):
    image = json.loads(read(["docker", "image", "inspect", reference]))[0]
    require(image["Os"] == "linux" and image["Architecture"] == "arm64" and image["Config"]["User"] == "10001:10001", "verified native non-root image")
    return image["Id"]


def prepare(image, test_image, source):
    if SETTINGS.exists():
        raise RuntimeError("Profile already configured; use up/status instead of resetting it.")
    if subprocess.run(["docker", "volume", "inspect", VOLUME], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        raise RuntimeError("A retained volume exists without configuration; recover its matching secrets.")
    source = Path(source).resolve(strict=True)
    require(source.is_file() and source.is_relative_to("/srv/forge/workspaces"), "Compose source is a staged project file")
    app, tests = image_id(image), image_id(test_image)
    import grp
    gid = grp.getgrnam("forge-ops").gr_gid
    ROOT.mkdir(mode=0o750)
    ROOT.chmod(0o750)
    os.chown(ROOT, 0, gid)
    secret_dir = ROOT / "secrets"
    secret_dir.mkdir(mode=0o750)
    secret_dir.chmod(0o750)
    os.chown(secret_dir, 0, gid)
    owner, password = secrets.token_hex(32), secrets.token_hex(32)
    values = {"owner_password": owner, "app_password": password,
              "owner_url": f"postgresql://forge_owner:{owner}@db:5432/forge_commerce?sslmode=disable",
              "app_url": f"postgresql://forge_app:{password}@db:5432/forge_commerce?sslmode=disable"}
    for name, value in values.items():
        path = secret_dir / name
        with open(path, "x", opener=lambda p, flags: os.open(p, flags, 0o400)) as output:
            output.write(value + "\n")
        # Local Compose binds the original file; uid/gid remapping is not relied on.
        os.chown(path, 0 if name == "owner_password" else 10001, 0 if name == "owner_password" else 10001)
    job_secrets()
    shutil.copyfile(source, ROOT / "compose.yaml")
    (ROOT / "compose.yaml").chmod(0o640)
    os.chown(ROOT / "compose.yaml", 0, gid)
    save({"phase": "staging", "image": app, "test_image": tests, "image_tag": image, "port": 18081, "volume": VOLUME, "payments_enabled": True})
    for name in ("settings.json", "stack.env"):
        os.chown(ROOT / name, 0, gid)
    run(["docker", "volume", "create", "--label", "io.forge.lab.owner=forge-runtime", VOLUME])
    run(["docker", "volume", "create", "--label", "io.forge.lab.owner=forge-runtime", "forge-runtime-rabbitdata"])
    compose("config", "--quiet")
    print("Prepared independent staging profile on loopback 18081. Native data is untouched.")


def url():
    return "http://127.0.0.1:" + str(config()["port"])


def request(path, body=None, key=None):
    headers = {}
    if body is not None:
        headers = {"Content-Type": "application/json", "Idempotency-Key": key}
    req = urllib.request.Request(url() + path, headers=headers, data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def ready():
    for _ in range(80):
        try:
            if request("/readyz")[0] == 200:
                return
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    raise RuntimeError("Container API did not become ready")


def up():
    compose("up", "-d", "--wait", "--wait-timeout", "100", "db")
    compose("run", "--rm", "--no-deps", "migrate")
    if config().get("payments_enabled"):
        compose("up", "-d", "--wait", "--wait-timeout", "180", "broker")
    if config().get("telemetry_enabled"):
        compose("up","-d","collector","prometheus","tempo","grafana")
    resume()
    ready()


def select_images(image, test_image):
    data = config()
    require(data["phase"] == "staging", "image selection targets the pre-cutover staging profile")
    data.update(image=image_id(image), test_image=image_id(test_image), image_tag=image)
    save(data)
    up()


def upgrade_images(image,test_image):
    data=config()
    require(data['phase']=='primary','image upgrade targets the current container primary')
    app,tests=image_id(image),image_id(test_image)
    backup()
    compose('stop',*consumers())
    before=fingerprint()
    data.update(previous_image=data['image'],image=app,test_image=tests,image_tag=image)
    save(data)
    try:
        compose('run','--rm','--no-deps','migrate')
        require(fingerprint()==before,'image patch preserves the full database including trace context and migration history')
        up()
        verify()
        evidence=Path('/srv/forge/artifacts')/('image-upgrade-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
        evidence.write_text(json.dumps({'image':app,'previous_image':data['previous_image'],'full_database_fingerprint':before,'all_rows_preserved':True},indent=2)+'\n')
        evidence.chmod(0o640)
        print('Image upgrade evidence:',evidence)
    except BaseException:
        print('The selected database remains authoritative. Repair with up; do not reset or use stale native data.',file=sys.stderr)
        raise


def db(*args, **kwargs):
    return compose("exec", "-T", "db", *args, **kwargs)


def fingerprint(native=False, database="forge_commerce", business_only=False, trace_upgrade=False):
    # Inspect first so the same backup code works before/after an expand migration.
    tables = ["products","inventory","orders","order_items","order_requests"]
    if not business_only:
        tables += ["schema_migrations","payments","outbox_events","payment_inbox","fake_charges"]
    if trace_upgrade:
        tables.remove('schema_migrations')
    def sql(query):
        args=["psql","-XAt","--dbname="+database,"-c",query]
        return (run(["runuser","-u","postgres","--",*args],stdout=subprocess.PIPE) if native else db(*args,"-U","forge_owner",stdout=subprocess.PIPE)).stdout
    existing = set(sql("SELECT tablename FROM pg_tables WHERE schemaname='commerce'").decode().splitlines())
    parts=[]
    for table in tables:
        row="to_jsonb(t) - 'traceparent'" if trace_upgrade and table=='outbox_events' else "to_jsonb(t)"
        value=f"(SELECT jsonb_agg(row ORDER BY row::text) FROM (SELECT {row} AS row FROM commerce.{table} t) s)" if table in existing else "null"
        parts.extend(["'"+table+"'",value])
    query="SELECT jsonb_build_object("+",".join(parts)+");"
    args = ["psql", "-XAt", "--dbname=" + database, "-c", query]
    if native:
        output = run(["runuser", "-u", "postgres", "--", *args], stdout=subprocess.PIPE).stdout
    else:
        output = db(*args, "-U", "forge_owner", stdout=subprocess.PIPE).stdout
    # Normalize JSON so client serialization whitespace is not a false mismatch.
    normalized = json.dumps(json.loads(output), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(normalized.encode()).hexdigest()


def enable_telemetry(image,test_image,source):
    data=config()
    require(data['phase']=='primary' and data.get('payments_enabled') and not data.get('telemetry_enabled'),'first telemetry upgrade targets the payment primary')
    app,tests=image_id(image),image_id(test_image)
    source=Path(source).resolve(strict=True)
    require(source.is_relative_to('/srv/forge/workspaces') and (source/'deploy/containers/compose.yaml').is_file(),'upgrade source is a complete staged snapshot')
    import observability_config
    observability_config.install(source/'deploy/observability')
    backup()
    compose('stop',*consumers())
    before=fingerprint(trace_upgrade=True)
    try:
        shutil.copyfile(ROOT/'compose.yaml',ROOT/'compose-before-telemetry.yaml')
        shutil.copyfile(source/'deploy/containers/compose.yaml',ROOT/'compose.yaml')
        (ROOT/'compose.yaml').chmod(0o640)
        data.update(previous_image=data['image'],image=app,test_image=tests,image_tag=image,telemetry_enabled=True)
        save(data)
        compose('config','--quiet')
        compose('run','--rm','--no-deps','migrate')
        require(fingerprint(trace_upgrade=True)==before,'all order, inventory, payment, ledger, inbox and existing event data survived the additive trace migration')
        up()
        verify()
        report=Path('/srv/forge/artifacts')/('telemetry-upgrade-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
        report.write_text(json.dumps({'image':app,'previous_image':data['previous_image'],'all_preexisting_business_rows_preserved':True,'telemetry_enabled':True},indent=2)+'\n')
        report.chmod(0o640)
        print('Telemetry upgrade evidence:',report)
    except BaseException:
        print('Database remains primary; repair the selected configuration with up. Do not reset volumes or revert to the native database.',file=sys.stderr)
        raise


def verify_telemetry_upgrade(archive):
    require(config().get('telemetry_enabled') and config()['phase']=='primary','telemetry profile is primary')
    archive=Path(archive).resolve(strict=True)
    require(archive.is_file() and archive.parent==Path('/var/backups/forge/containers') and archive.suffix=='.dump','comparison uses a protected project backup')
    target='forge_upgrade_compare_'+uuid.uuid4().hex
    created=False
    compose('stop',*consumers())
    try:
        db('createdb','-U','forge_owner',target)
        created=True
        with archive.open('rb') as source:
            db('pg_restore','--exit-on-error','--no-owner','--no-acl','-U','forge_owner','-d',target,stdin=source)
        before=fingerprint(database=target,trace_upgrade=True)
        require(fingerprint(trace_upgrade=True)==before,'restored pre-upgrade backup and current database have exactly matching business data')
        evidence=Path('/srv/forge/artifacts')/('telemetry-upgrade-verified-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
        evidence.write_text(json.dumps({'image':config()['image'],'archive':str(archive),'business_fingerprint':before,'all_preexisting_business_rows_preserved':True,'excluded_fields':['schema_migrations','outbox_events.traceparent'],'comparison_uses_separate_restored_database':True},indent=2)+'\n')
        evidence.chmod(0o640)
        print('Evidence:',evidence)
    finally:
        if created: db('dropdb','-U','forge_owner',target)
        resume()
        ready()


def enable_payments(image,test_image,source):
    data=config()
    require(data["phase"]=="primary" and not data.get("payments_enabled"),"first payment upgrade targets the existing container primary")
    app,tests=image_id(image),image_id(test_image)
    source=Path(source).resolve(strict=True)
    require(source.is_file() and source.is_relative_to("/srv/forge/workspaces"),"upgrade Compose source is staged under the project workspace")
    if subprocess.run(["docker","volume","inspect","forge-runtime-rabbitdata"],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode==0:
        raise RuntimeError("A broker volume already exists; inspect its matching credentials before upgrade.")
    backup()
    compose("stop","api")
    before=fingerprint(business_only=True)
    try:
        job_secrets()
        run(["docker","volume","create","--label","io.forge.lab.owner=forge-runtime","forge-runtime-rabbitdata"])
        shutil.copyfile(ROOT / "compose.yaml",ROOT / "compose-before-payments.yaml")
        shutil.copyfile(source,ROOT / "compose.yaml")
        (ROOT / "compose.yaml").chmod(0o640)
        data.update(image=app,test_image=tests,image_tag=image,payments_enabled=True,previous_image=data["image"])
        save(data)
        compose("config","--quiet")
        compose("run","--rm","--no-deps","migrate")
        require(fingerprint(business_only=True)==before,"all pre-existing orders, inventory and request keys survived the expand migration")
        up()
        verify()
        report=Path("/srv/forge/artifacts")/("payment-upgrade-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+".json")
        report.write_text(json.dumps({"image":app,"previous_image":data["previous_image"],"existing_business_fingerprint":before,"existing_business_rows_preserved":True,"payments_enabled":True},indent=2)+"\n")
        report.chmod(0o640)
        print("Payment upgrade evidence:",report)
    except BaseException:
        print("Container database remains authoritative. Inspect configuration and repair with up; do not restart stale native data.",file=sys.stderr)
        raise


def activate_fresh():
    data=config()
    require(data["phase"]=="staging" and data.get("payments_enabled"),"fresh payment profile is staged")
    require(subprocess.run(["systemctl","is-active","--quiet","forge-commerce"]).returncode!=0,"no native API is serving")
    # A fresh rebuild must not silently bypass an existing native database.
    native=run(["runuser","-u","postgres","--","psql","-XAtqc","SELECT EXISTS(SELECT 1 FROM pg_database WHERE datname='forge_commerce')"],stdout=subprocess.PIPE).stdout.strip()
    require(native==b"f","no native commerce database requires migration")
    verify()
    data.update(phase="primary",port=8081,fresh_synthetic_data=True)
    save(data)
    run(["systemctl","disable","forge-commerce"])
    compose("up","-d","--no-deps","--force-recreate","--wait","api")
    verify()
    report=Path("/srv/forge/artifacts")/("fresh-activation-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+".json")
    report.write_text(json.dumps({"image":data["image"],"fresh_synthetic_data":True,"historical_database_restored":False,"loopback_port":8081},indent=2)+"\n")
    report.chmod(0o640)
    print("Fresh primary activation:",report)


def verify():
    ready()
    api_id = compose("ps", "-q", "api", stdout=subprocess.PIPE).stdout.decode().strip()
    db_id = compose("ps", "-q", "db", stdout=subprocess.PIPE).stdout.decode().strip()
    api, pg = [json.loads(read(["docker", "inspect", identity]))[0] for identity in (api_id, db_id)]
    require(api["State"]["Health"]["Status"] == "healthy" and pg["State"]["Health"]["Status"] == "healthy", "both container health checks pass")
    require(api["Config"]["User"] == "10001:10001" and api["HostConfig"]["ReadonlyRootfs"], "application is non-root with a read-only root filesystem")
    require("ALL" in api["HostConfig"]["CapDrop"] and "no-new-privileges:true" in api["HostConfig"]["SecurityOpt"], "application drops capabilities and cannot gain new privileges")
    bindings = api["HostConfig"]["PortBindings"]["8081/tcp"]
    require(len(bindings) == 1 and bindings[0]["HostIp"] == "127.0.0.1", "application is published only on host loopback")
    require(not pg["HostConfig"]["PortBindings"], "database has no published host port")
    db_networks = list(pg["NetworkSettings"]["Networks"])
    require(len(db_networks) == 1 and json.loads(read(["docker", "network", "inspect", db_networks[0]]))[0]["Internal"], "database is connected only to the internal backend network")
    require(api["NetworkSettings"]["Ports"].get("8081/tcp"), "application port mapping exists at runtime")
    require(api["HostConfig"]["Memory"] == 256 * 1024 * 1024 and pg["HostConfig"]["Memory"] == 512 * 1024 * 1024, "application/database memory budgets are enforced")
    require(all(c["HostConfig"]["RestartPolicy"]["Name"] == "unless-stopped" for c in (api, pg)), "both containers have automatic restart policies")
    require(not any(m["Destination"] in ("/var/run/docker.sock", "/run/secrets/owner_url", "/run/secrets/owner_password", "/run/secrets/app_password") for m in api["Mounts"]), "application cannot access Docker or owner credential mounts")
    for path in (ROOT / "secrets").iterdir():
        secret = path.read_text().strip()
        require(not any(secret in value for value in api["Config"]["Env"] + pg["Config"]["Env"]), "credential value absent from container configuration environment: " + path.name)
    permissions = db("psql", "-XAt", "-U", "forge_owner", "-d", "forge_commerce", "-c", "SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication FROM pg_roles WHERE rolname='forge_app'", stdout=subprocess.PIPE).stdout.strip()
    require(permissions == b"f", "runtime database role has no cluster administration privileges")
    with urllib.request.urlopen(url() + "/", timeout=5) as response:
        require(b"<html" in response.read().lower(), "built storefront is served from the application image")
    if config()["phase"] == "primary":
        require(subprocess.run(["systemctl", "is-active", "--quiet", "forge-commerce"]).returncode != 0 and subprocess.run(["systemctl", "is-enabled", "--quiet", "forge-commerce"]).returncode != 0, "retired native API is inactive and disabled")
    if config().get("payments_enabled"):
        for service in ("relay","worker","broker"):
            identity=compose("ps","-q",service,stdout=subprocess.PIPE).stdout.decode().strip()
            item=json.loads(read(["docker","inspect",identity]))[0]
            require(item["State"]["Health"]["Status"]=="healthy" and not item["HostConfig"]["PortBindings"],service+" dependency check passes with no host ports")
            require(item["HostConfig"]["ReadonlyRootfs"] and item["HostConfig"]["RestartPolicy"]["Name"]=="unless-stopped",service+" has a read-only root and restart policy")
            if service!="broker":
                expected={"/run/secrets/jobs_url","/run/secrets/"+service+"_url"}
                require(item["Config"]["User"]=="10001:10001" and {m["Destination"] for m in item["Mounts"]}==expected,service+" has only its scoped database and broker files")
        require({m["Destination"] for m in api["Mounts"]}=={"/run/secrets/app_url"},"API has no broker or worker credential")
    if config().get('telemetry_enabled'):
        for service,uid in [('collector','10001:10001'),('prometheus','65534:65534'),('tempo','10001:10001'),('grafana','472:472')]:
            identity=compose('ps','-q',service,stdout=subprocess.PIPE).stdout.decode().strip()
            item=json.loads(read(['docker','inspect',identity]))[0]
            require(item['State']['Running'] and item['Config']['User']==uid and item['HostConfig']['ReadonlyRootfs'],service+' is running non-root with read-only root')
            require(monitoring_budget_matches(service,item['HostConfig']) and 'ALL' in item['HostConfig']['CapDrop'] and item['HostConfig']['RestartPolicy']['Name']=='unless-stopped',service+' has its exact memory/CPU budgets, dropped capabilities and restart policy')
            require(not any(m['Destination']=='/var/run/docker.sock' for m in item['Mounts']),service+' has no Docker socket')
            bindings=item['HostConfig']['PortBindings'] or {}
            require(all(b['HostIp']=='127.0.0.1' for group in bindings.values() for b in group),service+' publishes only to loopback, if at all')
            require('forge-runtime_backend' not in item['NetworkSettings']['Networks'],service+' cannot reach the database backend network')
        for endpoint in ['http://127.0.0.1:9090/-/ready','http://127.0.0.1:3200/ready','http://127.0.0.1:3000/api/health']:
            for attempt in range(60):
                try:
                    with urllib.request.urlopen(endpoint,timeout=2) as response:
                        if response.status==200: break
                except OSError:
                    if attempt==59: raise
                    time.sleep(1)
            require(True,'monitoring endpoint ready: '+endpoint)
        with urllib.request.urlopen('http://127.0.0.1:3000/api/dashboards/uid/forge-runtime',timeout=5) as response:
            require(json.load(response)['dashboard']['uid']=='forge-runtime','versioned Grafana dashboard is provisioned')
    print("Profile:", config()["phase"], "port:", config()["port"])


def exercise():
    require(config()["phase"] == "staging", "incident targets the disposable staging profile")
    compose("run", "--rm", "--no-deps", "test")
    product = next(p for p in request("/api/v1/products")[1]["products"] if p["available"] > 0)
    key = "container-smoke-" + uuid.uuid4().hex
    body = {"items": [{"product_id": product["id"], "quantity": 1}]}
    status, created = request("/api/v1/orders", body, key)
    require(status == 201, "staging order committed")
    compose("up", "-d", "--no-deps", "--force-recreate", "--wait", "api")
    ready()
    require(request("/api/v1/orders", body, key)[1]["order"] == created["order"], "application container replacement retains the original retry outcome")
    before = request("/healthz")[1]["instance_id"]
    try:
        compose("stop", "db")
        require(request("/healthz")[0] == 200 and request("/readyz")[0] == 503, "database outage separates liveness from readiness")
        require(request("/api/v1/orders", body, key)[0] == 503, "writes fail visibly during dependency outage")
    finally:
        compose("up", "-d", "--wait", "db")
        ready()
    require(request("/healthz")[1]["instance_id"] == before, "same API process recovers after its database returns")
    compose("stop", *consumers())
    compose("up", "-d", "--force-recreate", "--wait", "db")
    compose("up", "-d", "--wait", "api")
    ready()
    status, replay = request("/api/v1/orders", body, key)
    stock = next(p["available"] for p in request("/api/v1/products")[1]["products"] if p["id"] == product["id"])
    require(status == 200 and replay["order"] == created["order"] and stock == product["available"] - 1, "database container replacement retains its volume, order, key and stock")
    backup()
    verify()
    evidence = Path("/srv/forge/artifacts") / ("container-exercise-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + ".json")
    evidence.write_text(json.dumps({"image": config()["image"], "database_acceptance_passed": True, "order_id": created["order"]["id"], "api_replacement": True, "database_outage_recovery": True, "database_replacement": True, "dump_restore_verified": True, "phase": "staging"}, indent=2) + "\n")
    evidence.chmod(0o640)
    print("Exercise evidence:", evidence)


def backup():
    archive_dir = Path("/var/backups/forge/containers")
    archive_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + secrets.token_hex(3)
    archive = archive_dir / (stamp + ".dump")
    target = "forge_restore_" + stamp.lower()
    created = False
    compose("stop", *consumers())
    try:
        before = fingerprint()
        with archive.open("xb") as output:
            db("pg_dump", "-Fc", "-U", "forge_owner", "forge_commerce", stdout=output)
        resume()
        db("createdb", "-U", "forge_owner", target)
        created = True
        with archive.open("rb") as source:
            db("pg_restore", "--exit-on-error", "--no-owner", "--no-acl", "-U", "forge_owner", "-d", target, stdin=source)
        require(fingerprint(database=target) == before, "container database dump restores with every business table matching")
        archive.with_suffix(".verified.json").write_text(json.dumps({"archive": str(archive), "fingerprint": before, "restore_verified": True, "independent_backup": False}, indent=2) + "\n")
    finally:
        if created:
            db("dropdb", "-U", "forge_owner", target)
        resume()
        ready()
    print("Local verified archive:", archive)
    return archive


def export_backup():
    # Export synthetic database content and public recovery metadata only.
    # Role passwords/SSH keys/operational secret files are never included.
    import grp
    archive=backup()
    gid=grp.getgrnam("forge-ops").gr_gid
    parent=Path("/srv/forge/backup-exports")
    parent.mkdir(mode=0o750,exist_ok=True)
    parent.chmod(0o750)
    os.chown(parent,0,gid)
    destination=parent/archive.stem
    destination.mkdir(mode=0o750)
    destination.chmod(0o750)
    os.chown(destination,0,gid)
    exported=destination/"database.dump"
    shutil.copyfile(archive,exported)
    verified=json.loads(archive.with_suffix(".verified.json").read_text())
    metadata=destination/"manifest.json"
    metadata.write_text(json.dumps({"format":"forge-postgres-backup-v1","archive_sha256":hashlib.sha256(exported.read_bytes()).hexdigest(),"fingerprint":verified["fingerprint"],"source_host":socket.gethostname(),"image":config()["image"],"created_at":datetime.now(timezone.utc).isoformat(),"same_host_restore_verified":True,"credentials_included":False},indent=2)+"\n")
    for path in (exported,metadata):
        os.chown(path,0,gid)
        path.chmod(0o640)
    print("Operator-readable synthetic backup export:",destination)


def cutover():
    data = config()
    require(data["phase"] == "staging" and data["port"] == 18081, "only the initial staging clone is eligible for replacement")
    volume = json.loads(read(["docker", "volume", "inspect", VOLUME]))[0]
    require(volume["Labels"]["io.forge.lab.owner"] == "forge-runtime", "reset target is the explicitly owned staging volume")
    compose("stop", *consumers())
    run(["systemctl", "stop", "forge-commerce"])
    published = False
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    archive = Path("/var/backups/forge") / ("native-to-container-" + stamp + ".dump")
    try:
        before = fingerprint(native=True,business_only=True)
        with archive.open("xb") as output:
            run(["runuser", "-u", "postgres", "--", "pg_dump", "-Fc", "forge_commerce"], stdout=output)
        # This database is a new staging clone only. Native data is never dropped.
        db("dropdb", "--force", "-U", "forge_owner", "forge_commerce")
        db("createdb", "-U", "forge_owner", "forge_commerce")
        with archive.open("rb") as source:
            db("pg_restore", "--exit-on-error", "--no-owner", "--no-acl", "-U", "forge_owner", "-d", "forge_commerce", stdin=source)
        compose("run", "--rm", "--no-deps", "migrate")
        require(fingerprint(business_only=True) == before, "all native business rows transferred exactly; migrations expanded forward")
        compose("up", "-d", "--wait", "api")
        ready()
        # From this point onward the container DB is authoritative. Never restart
        # stale native data automatically after accepting potential new writes.
        data.update(phase="primary", port=8081, native_dump=str(archive), migrated_fingerprint=before)
        save(data)
        published = True
        run(["systemctl", "disable", "forge-commerce"])
        compose("up", "-d", "--no-deps", "--force-recreate", "--wait", "api")
        resume()
        ready()
        verify()
        evidence = Path("/srv/forge/artifacts") / ("container-cutover-" + stamp + ".json")
        evidence.write_text(json.dumps({"image": data["image"], "native_dump": str(archive), "fingerprint": before, "container_database_primary": True, "native_service_disabled": True, "loopback_port": 8081}, indent=2) + "\n")
        evidence.chmod(0o640)
        print("Container profile is primary; retained native database is a pre-cutover archive.")
        print("Evidence:", evidence)
    except BaseException:
        if not published:
            run(["systemctl", "start", "forge-commerce"])
            print("Native service resumed; no container primary was published.", flush=True)
        else:
            print("Container database remains primary. Repair it; do not fall back to stale native writes.", file=sys.stderr)
        raise


def main():
    os.umask(0o077)
    if socket.gethostname() != "mac-svr":
        raise SystemExit("This profile targets mac-svr only.")
    action = sys.argv[1] if len(sys.argv) > 1 else "status"
    if action == "status":
        print("Phase:", config()["phase"])
        compose("ps")
        return
    if os.geteuid() != 0:
        raise SystemExit("Run maintenance actions through sudo.")
    lock = open("/run/lock/forge-container-stack.lock", "w")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    if action == "setup" and len(sys.argv) == 5:
        prepare(*sys.argv[2:])
    elif action == "up":
        up()
    elif action == "select-images" and len(sys.argv) == 4:
        select_images(*sys.argv[2:])
    elif action == 'upgrade-images' and len(sys.argv)==4:
        upgrade_images(*sys.argv[2:])
    elif action == "verify":
        verify()
    elif action == "exercise":
        exercise()
    elif action == "backup":
        backup()
    elif action == "export-backup":
        export_backup()
    elif action == "cutover":
        cutover()
    elif action == "enable-payments" and len(sys.argv)==5:
        enable_payments(*sys.argv[2:])
    elif action == "activate-fresh":
        activate_fresh()
    elif action == "enable-telemetry" and len(sys.argv)==5:
        enable_telemetry(*sys.argv[2:])
    elif action == 'verify-telemetry-upgrade' and len(sys.argv)==3:
        verify_telemetry_upgrade(sys.argv[2])
    else:
        raise SystemExit("Usage: container-stack status|setup IMAGE TEST_IMAGE COMPOSE_FILE|select-images IMAGE TEST_IMAGE|upgrade-images IMAGE TEST_IMAGE|enable-payments IMAGE TEST_IMAGE COMPOSE_FILE|enable-telemetry IMAGE TEST_IMAGE SOURCE_DIR|verify-telemetry-upgrade ARCHIVE|up|verify|exercise|backup|export-backup|cutover|activate-fresh")


if __name__ == "__main__":
    main()
