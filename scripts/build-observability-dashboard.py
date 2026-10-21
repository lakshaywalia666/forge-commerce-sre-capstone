"""Rebuild the provisioned Grafana dashboard from explicit, reviewable PromQL."""
import json
from pathlib import Path

panels = []


def panel(title, expressions, unit, description, kind='timeseries'):
    index=len(panels)
    panels.append({
        'id':index+1,'title':title,'type':kind,'description':description,
        'gridPos':{'x':(index%2)*12,'y':(index//2)*8,'w':12,'h':8},
        'datasource':{'type':'prometheus','uid':'forge-prometheus'},
        'targets':[{'refId':chr(65+i),'expr':expr,'legendFormat':legend,'range':True} for i,(expr,legend) in enumerate(expressions)],
        'fieldConfig':{'defaults':{'unit':unit,'min':0,**({'max':1} if unit=='percentunit' else {}),'color':{'mode':'palette-classic'}},'overrides':[]},
        'options':{'legend':{'displayMode':'list','placement':'bottom'},'tooltip':{'mode':'multi'}}
    })


panel('API request rate', [('sum by(route)(rate(forge_http_requests_total{service_name="forge-api"}[1m]))','{{route}}')], 'reqps', 'API routes only. Liveness/readiness probes and static assets are excluded.')
panel('API latency · p50 / p95', [(f'histogram_quantile({q},sum by(le)(rate(forge_http_duration_seconds_bucket{{service_name="forge-api"}}[1m])))',label) for q,label in [(.5,'p50'),(.95,'p95')]], 's', 'Histogram estimates over one minute. Low traffic can make percentiles noisy; this is a lab baseline.')
panel('HTTP responses by status', [('sum by(status)(rate(forge_http_requests_total{service_name="forge-api"}[1m]))','{{status}}')], 'reqps', '4xx validation/conflict responses are shown separately from 5xx server errors.')
panel('API server error ratio', [('(sum(rate(forge_http_requests_total{service_name="forge-api",status=~"5.."}[1m])) or vector(0)) / sum(rate(forge_http_requests_total{service_name="forge-api"}[1m]))','5xx ratio')], 'percentunit', 'No traffic is unknown, rather than a fabricated zero-error success.')
panel('Pending payments / unprocessed events', [('forge_payments_pending','pending payments'),('forge_outbox_unprocessed','unprocessed events'),('forge_outbox_unpublished_due','due, never published')], 'short', 'Authoritative PostgreSQL state observed by the relay. This is not RabbitMQ ready/unacked queue depth.')
panel('Oldest pending payment', [('forge_payment_oldest_pending_seconds','oldest pending')], 's', 'Age starts at order creation and includes scheduled retry delays. A stopped worker should make this rise.')
panel('Worker processing outcomes', [('sum by(outcome)(rate(forge_worker_deliveries_total[1m]))','{{outcome}}')], 'ops', 'Committed processing result or duplicate/poison/dependency error. Delivery and provider charge counts differ.')
panel('Relay publishing outcomes', [('sum by(outcome)(rate(forge_relay_operations_total[1m]))','{{outcome}}')], 'ops', 'Published includes republished deliveries. It does not imply exactly-once consumption.')
panel('Process telemetry freshness', [('time()-max by(service_name)(forge_process_heartbeat_seconds)','{{service_name}}')], 's', 'Missing telemetry is not proof of a dead business process. Inspect both process and export path; stale series expire.')
panel('Backlog query / collector health', [('forge_backlog_observation_success','backlog SQL success'),('up{job="forge-otel"}','collector scrape success')], 'short', 'A failed measurement reports failure, not zero backlog. Values should be one.')

dashboard={'uid':'forge-runtime','title':'Forge · Runtime and payments','description':'Live lab measurements: RED signals, durable work backlog and telemetry freshness. See the observability runbook for controlled incidents and limits.','schemaVersion':41,'version':1,'editable':False,'refresh':'5s','time':{'from':'now-15m','to':'now'},'tags':['forge','lab','payments'],'panels':panels,'links':[{'title':'Trace viewer','type':'link','url':'/d/forge-trace','targetBlank':False},{'title':'Prometheus alerts','type':'link','url':'http://127.0.0.1:9090/alerts','targetBlank':True}]}
target=Path(__file__).resolve().parent.parent/'deploy/observability/dashboards/forge.json'
target.parent.mkdir(parents=True,exist_ok=True)
target.write_text(json.dumps(dashboard,indent=2)+'\n',encoding='utf-8')
print('Generated:',target)

trace_dashboard={
    'uid':'forge-trace','title':'Forge · Checkout trace','schemaVersion':41,'version':1,'editable':False,
    'time':{'from':'now-1h','to':'now'},'tags':['forge','lab','traces'],
    'templating':{'list':[{'name':'trace_id','label':'Trace ID','type':'textbox','query':'','current':{'text':'','value':''},'hide':0}]},
    'links':[{'title':'Runtime dashboard','type':'link','url':'/d/forge-runtime'}],
    'panels':[
        {'id':1,'type':'text','title':'Follow a checkout','gridPos':{'x':0,'y':0,'w':24,'h':3},'options':{'mode':'markdown','content':'Paste the 32-character **X-Trace-ID** from a checkout response into **Trace ID** above, then press Enter. This read-only view shows the API → relay → worker → simulated provider, including scheduled retries. Trace data has six-hour retention.'}},
        {'id':2,'type':'traces','title':'Checkout spans','gridPos':{'x':0,'y':3,'w':24,'h':18},'datasource':{'type':'tempo','uid':'forge-tempo'},'targets':[{'refId':'A','queryType':'traceql','query':'${trace_id}','datasource':{'type':'tempo','uid':'forge-tempo'}}],'options':{}}
    ]
}
trace_target=target.with_name('trace.json')
trace_target.write_text(json.dumps(trace_dashboard,indent=2)+'\n',encoding='utf-8')
print('Generated:',trace_target)
