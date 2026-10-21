#!/usr/bin/env python3
"""Restore missing host IPv4 gateways on the Forge and default Docker bridges.

This does not explain why addresses were removed. It never creates networks,
flushes addresses/routes, restarts workloads, or changes physical/Tailscale IPs.
"""
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys

NETWORKS=['bridge','forge-runtime_frontend','forge-runtime_backend','forge-runtime_telemetry']


def require(condition, description):
    if not condition:
        raise SystemExit(description)


def output(args):
    return json.loads(subprocess.check_output(args,text=True))


def inspect():
    result=[]
    for network in output(['docker','network','inspect',*NETWORKS]):
        require(network['Name'] in NETWORKS and network['Driver']=='bridge' and network['Scope']=='local', 'Unexpected network type')
        require(re.fullmatch('[a-f0-9]{64}',network['Id']), 'Unexpected network ID')
        if network['Name']=='bridge':
            options=network.get('Options') or {}
            require(options.get('com.docker.network.bridge.default_bridge')=='true' and options.get('com.docker.network.bridge.name')=='docker0', 'Expected the built-in docker0 bridge')
            interface='docker0'
        else:
            require((network.get('Labels') or {}).get('com.docker.compose.project')=='forge-runtime', 'Expected Forge Compose ownership')
            interface='br-'+network['Id'][:12]
        link=output(['ip','-d','-j','link','show','dev',interface])[0]
        require(link['linkinfo']['info_kind']=='bridge', 'Expected a Linux bridge')
        configurations=network['IPAM']['Config']
        require(len(configurations)==1, 'Expected one IPv4 subnet')
        subnet=ipaddress.ip_network(configurations[0]['Subnet'])
        gateway=ipaddress.ip_address(configurations[0]['Gateway'])
        require(subnet.version==4 and subnet.subnet_of(ipaddress.ip_network('172.16.0.0/12')) and gateway in subnet, 'Unexpected gateway or subnet')
        expected=str(gateway)+'/'+str(subnet.prefixlen)
        information=output(['ip','-j','-4','address','show','dev',interface])
        addresses=information[0].get('addr_info',[]) if information else []
        current=[a['local']+'/'+str(a['prefixlen']) for a in addresses]
        require(not current or current==[expected], 'Refusing to replace unexpected bridge addresses')
        result.append({'network':network['Name'],'interface':interface,'expected':expected,'current':current})
    return result


def main():
    require(socket.gethostname()=='mac-svr', 'Run on mac-svr only')
    require(sys.argv[1:] in [[],['--apply']], 'Use no arguments for inspection or --apply for repair')
    before=inspect()
    print(json.dumps(before,indent=2),flush=True)
    if not sys.argv[1:]: return
    require(os.geteuid()==0,'Use sudo for the explicit --apply action')
    target=Path('/srv/forge/artifacts')/('bridge-address-repair-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
    evidence={'before':before,'started_at':datetime.now(timezone.utc).isoformat(),'root_cause_established':False}
    target.write_text(json.dumps(evidence,indent=2)+'\n');target.chmod(0o640)
    for bridge in before:
        if bridge['current']: continue
        subprocess.run(['ip','address','add',bridge['expected'],'dev',bridge['interface']],check=True)
    after=inspect()
    require(all(b['current']==[b['expected']] for b in after), 'Bridge restoration did not match Docker metadata')
    evidence.update(after=after,restored=True,finished_at=datetime.now(timezone.utc).isoformat())
    target.write_text(json.dumps(evidence,indent=2)+'\n')
    print('PASS: expected host bridge addresses restored. Evidence:',target)


if __name__=='__main__':main()
