import json
from pathlib import Path

t1 = json.loads(Path(r'C:\Users\ali.abbasi\projects\footprint-crosssell\src\footprint_opt15\n8n\fp_benchmark_eu_discovery.json').read_text(encoding='utf-8'))

t1['name'] = 'fp_benchmark_eu_t2_discovery'
t1['tags'] = [{'name': 'footprint-option15'}, {'name': 'benchmark-eu-t2'}]

for n in t1['nodes']:
    if n['name'] == 'Set run_id':
        n['parameters']['assignments']['assignments'][0]['value'] = "={{ 'bm-eu2-' + $now.format('yyyyLLdd-HHmmss') }}"
    if n['name'] == 'Get Approved Jobs':
        n['parameters']['query'] = n['parameters']['query'].replace('BENCHMARK_EU', 'BENCHMARK_EU_T2')
    if n['name'] == 'Mark jobs DONE':
        n['parameters']['query'] = n['parameters']['query'].replace('BENCHMARK_EU', 'BENCHMARK_EU_T2')

out = Path(r'C:\Users\ali.abbasi\projects\footprint-crosssell\src\footprint_opt15\n8n\fp_benchmark_eu_t2_discovery.json')
out.write_text(json.dumps(t1, indent=2, ensure_ascii=False), encoding='utf-8')
print(f'wrote {out}')
print(f'Nodes: {len(t1["nodes"])}, Connections: {len(t1["connections"])}')
