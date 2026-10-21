#!/usr/bin/env python3
"""Disable the paired VMware power scripts that flush Docker bridge addresses.

For this stationary mac-svr lab only. Ubuntu networkd retains DHCP management.
No package-owned scripts, adapter configuration or application data are changed.
"""
import configparser
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess


def require(condition, description):
    if not condition:
        raise SystemExit(description)


def main():
    require(os.geteuid() == 0 and socket.gethostname() == "mac-svr", "Run through sudo on mac-svr only")
    require(subprocess.check_output(["systemd-detect-virt"], text=True).strip() == "vmware", "Expected VMware guest")
    config = Path("/etc/vmware-tools/tools.conf")
    before = config.read_bytes() if config.exists() else None
    for action in ("suspend", "resume"):
        hooks = Path("/etc/vmware-tools/scripts") / (action + "-vm-default.d")
        require(not hooks.exists() or not any(hooks.iterdir()), "Custom power hooks exist; inspect before disabling")
        parsed = configparser.ConfigParser(interpolation=None)
        if before:
            parsed.read_string(before.decode())
        if parsed.get("powerops", action + "-script", fallback=None) == "":
            continue
        current = subprocess.check_output(["vmware-toolbox-cmd", "script", action, "current"], text=True).strip()
        require(current == "/etc/vmware-tools/" + action + "-vm-default", "Refusing to replace a custom power script")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = Path("/var/backups/forge/vmware-tools") / stamp
    backup.mkdir(parents=True, mode=0o700)
    backup.chmod(0o700)
    if before is not None:
        saved = backup / "tools.conf"
        saved.write_bytes(before)
        saved.chmod(0o600)
    try:
        for action in ("suspend", "resume"):
            subprocess.run(["vmware-toolbox-cmd", "script", action, "disable"], check=True)
        parsed = configparser.ConfigParser(interpolation=None)
        parsed.read(config)
        require(all(parsed.get("powerops", a + "-script", fallback=None) == "" for a in ("suspend", "resume")), "Paired scripts were not both disabled")
        subprocess.run(["systemctl", "restart", "open-vm-tools"], check=True)
        subprocess.run(["systemctl", "is-active", "--quiet", "open-vm-tools"], check=True)
    except BaseException:
        if before is None:
            config.unlink(missing_ok=True)
        else:
            shutil.copyfile(backup / "tools.conf", config)
            config.chmod(0o600)
        subprocess.run(["systemctl", "restart", "open-vm-tools"], check=False)
        raise
    evidence = Path("/srv/forge/artifacts") / ("vmware-network-protection-" + stamp + ".json")
    evidence.write_text(json.dumps({"host": socket.gethostname(), "applied_at": stamp,
        "suspend_script_disabled": True, "resume_script_disabled": True,
        "prior_config_backup": str(backup), "prior_config_existed": before is not None,
        "physical_network_configuration_changed": False,
        "full_hypervisor_suspend_resume_tested": False}, indent=2) + "\n")
    evidence.chmod(0o640)
    print("PASS: paired VMware network power scripts disabled; open-vm-tools active.")
    print("Evidence:", evidence)
    print("Rollback: sudo vmware-toolbox-cmd script suspend enable; sudo vmware-toolbox-cmd script resume enable; sudo systemctl restart open-vm-tools")


if __name__ == "__main__":
    main()
