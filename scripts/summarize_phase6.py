import json
import sys

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

res = json.load(open('data/phase6_production_results.json', encoding='utf-8'))

print("| Destination | Grounding | Dining | Rec. Quality | Route Quality | Coordinates | Destination Correct |")
print("| :--- | :---: | :---: | :---: | :---: | :---: | :---: |")

for r in res:
    city = r['scenario']['city']
    poi_g = f"{r['poi_grounding_pct']}%"
    din_g = f"{r['dining_grounding_pct']}%"
    rec_q = f"{r['rec_quality']['recommendation_quality_score']}%"
    evaluable_routes = [d for d in r['daily_routes'] if d['is_evaluable']]
    if evaluable_routes:
        avg_d = sum(d['total_distance_km'] for d in evaluable_routes) / len(evaluable_routes)
        has_w = any(d['warnings'] for d in evaluable_routes)
        warn_tag = "WARN" if has_w else "OPTIMAL"
        route_str = f"{avg_d:.1f} km/day ({warn_tag})"
    else:
        route_str = "N/A"
    coords = f"{r['coords_integrity_pct']}%"
    dest_c = "✓ Correct" if r['dest_correct'] else "✗ Incorrect"
    print(f"| {city:<11} | {poi_g:^9} | {din_g:^6} | {rec_q:^12} | {route_str:^13} | {coords:^11} | {dest_c:^19} |")
