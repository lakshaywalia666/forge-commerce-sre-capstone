#!/usr/bin/env python3
"""Controlled synthetic lab incidents; always restart only the services we stop.
Run as the mac-svr operator after the telemetry upgrade. No secrets are read.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

API='http://127.0.0.1:8081'
PROM='http://127.0.0.1:9090'
TEMPO='http://127.0.0.1:3200'
report={}


def request(base,path,body=None,key=None):
    headers={'Accept':'application/json'}
    if body is not None: headers.update({'Content-Type':'application/json','Idempotency-Key':key})
    req=urllib.request.Request(base+path,headers=headers,data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req,timeout=12) as r: return r.status,json.load(r),dict(r.headers)
    except urllib.error.HTTPError as e: return e.code,json.load(e),dict(e.headers)


def wait(check,timeout=65):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try:
            value=check()
            if value: return value
        except (OSError,ValueError,KeyError): pass
        time.sleep(1)
    raise RuntimeError('Timed out waiting for the recorded acceptance condition')


def query(expression):
    code,data,_=request(PROM,'/api/v1/query?'+urllib.parse.urlencode({'query':expression}))
    if code!=200 or data['status']!='success': raise RuntimeError('Prometheus query failed')
    return data['data']['result']


def value(expression):
    data=query(expression)
    return float(data[0]['value'][1]) if data else None


def alerts():
    return request(PROM,'/api/v1/alerts')[1]['data']['alerts']


def create(product,scenario):
    status,data,headers=request(API,'/api/v1/orders',{'items':[{'product_id':product,'quantity':1}],'fake_payment':scenario},'observability-'+uuid.uuid4().hex)
    assert status==201,(status,data)
    trace_id=next((v for k,v in headers.items() if k.lower()=='x-trace-id'),'')
    assert len(trace_id)==32,'missing request trace ID'
    return {'order_id':data['order']['id'],'trace_id':trace_id,'scenario':scenario}


def settled(order,status):
    code,data,_=request(API,'/api/v1/orders/'+order['order_id']+'/payment')
    return data['payment'] if code==200 and data['payment']['status']==status else None


def trace_services(trace_id):
    code,data,_=request(TEMPO,'/api/traces/'+trace_id)
    if code!=200: return None
    resources=data.get('batches',data.get('resourceSpans',[]))
    services=set()
    names=[]
    for batch in resources:
        for attr in batch.get('resource',{}).get('attributes',[]):
            if attr['key']=='service.name': services.add(attr['value'].get('stringValue',''))
        for scope in batch.get('scopeSpans',[]):
            names.extend(s['name'] for s in scope.get('spans',[]))
    if not {'forge-api','forge-relay','forge-worker'}<=services: return None
    # The last worker batch can arrive after the payment has already settled.
    # Service presence alone is not proof that all five attempts were exported.
    if any(names.count(name)<5 for name in ['payment publish','payment consume','payment settle','simulated provider transaction']): return None
    return {'services':sorted(services),'span_names':names}


def main():
    assert socket.gethostname()=='mac-svr','This experiment targets the dedicated mac-svr lab only'
    assert request(API,'/readyz')[0]==200
    wait(lambda:len(query('forge_process_heartbeat_seconds'))==3)
    assert value('forge_payments_pending')==0,'Start only with a settled lab backlog'
    products=request(API,'/api/v1/products')[1]['products']
    product=next(p for p in products if p['available']>=3)
    report['started_at']=datetime.now(timezone.utc).isoformat()
    report['stock_before']={p['id']:p['available'] for p in products}
    stopped=[]
    try:
        subprocess.run(['docker','stop','forge-runtime-worker-1'],check=True,stdout=subprocess.DEVNULL)
        stopped.append('forge-runtime-worker-1')
        orders=[create(product['id'],'decline') for _ in range(2)]
        wait(lambda:value('forge_payments_pending')==2)
        print('PASS: stopped worker produces a measured backlog of two',flush=True)
        firing=wait(lambda: (a if {'ForgeProcessTelemetryMissing','ForgePaymentBacklogOld'}<={x['labels']['alertname'] for x in a if x['state']=='firing'} else None) if (a:=alerts()) else None)
        report['outage_alerts']=firing
        report['oldest_pending_during_outage_seconds']=value('forge_payment_oldest_pending_seconds')
        subprocess.run(['docker','start','forge-runtime-worker-1'],check=True,stdout=subprocess.DEVNULL)
        stopped.remove('forge-runtime-worker-1')
        for order in orders: order['payment']=wait(lambda:settled(order,'declined'))
        wait(lambda:value('forge_payments_pending')==0)
        wait(lambda:not [a for a in alerts() if a['state']=='firing'])
        report['worker_outage_orders']=orders
        print('PASS: worker and backlog alerts fired, work settled, stock returned and alerts cleared',flush=True)
        retry=create(product['id'],'always_fail')
        retry['payment']=wait(lambda:settled(retry,'failed'))
        assert retry['payment']['attempts']==5
        retry['trace']=wait(lambda:trace_services(retry['trace_id']))
        report['retry_trace']=retry
        print('PASS: one trace joins API, durable relay, worker and simulated provider across five attempts',flush=True)
        subprocess.run(['docker','stop','forge-runtime-collector-1'],check=True,stdout=subprocess.DEVNULL)
        stopped.append('forge-runtime-collector-1')
        started=time.monotonic()
        independent=create(product['id'],'decline')
        report['checkout_without_collector_seconds']=time.monotonic()-started
        independent['payment']=wait(lambda:settled(independent,'declined'))
        assert request(API,'/readyz')[0]==200
        report['collector_outage_order']=independent
        subprocess.run(['docker','start','forge-runtime-collector-1'],check=True,stdout=subprocess.DEVNULL)
        stopped.remove('forge-runtime-collector-1')
        wait(lambda:value('up{job="forge-otel"}')==1)
        wait(lambda:len(query('forge_process_heartbeat_seconds'))==3)
        wait(lambda:value('forge_payments_pending')==0)
        print('PASS: checkout and payment settlement continue while the collector is stopped',flush=True)
        code,_,_=request(API,'/api/v1/orders/not-a-uuid')
        assert code==400
        wait(lambda:(value('sum(forge_http_requests_total{status="400"})') or 0)>=1)
        final=request(API,'/api/v1/products')[1]['products']
        report['stock_after']={p['id']:p['available'] for p in final}
        assert report['stock_before']==report['stock_after'],'stock changed after final declines/exhaustion'
        report['all_stock_restored']=True
        report['http_400_observed_separately']=True
        report['limits']='Controlled lab incidents; no real payment, external notification, HA or production capacity claim.'
        report['completed_at']=datetime.now(timezone.utc).isoformat()
        target=Path('/srv/forge/artifacts')/('observability-acceptance-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
        target.write_text(json.dumps(report,indent=2)+'\n');target.chmod(0o640)
        print('PASS: complete. Evidence:',target,flush=True)
    finally:
        for name in reversed(stopped): subprocess.run(['docker','start',name],check=True,stdout=subprocess.DEVNULL)


if __name__=='__main__': main()
