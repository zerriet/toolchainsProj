"""Re-run from project root: uv run python scripts/check_modelling_readiness.py."""
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
import polars as pl
from toolchainproj.study import pipeline
from toolchainproj.study.checks import check_departures, check_legs
from toolchainproj.study.provenance import sha256, write_manifest
from toolchainproj.study.download import bts_hashes, verify_weather
from toolchainproj.loadData import flight_months

ROOT=Path.cwd()
OUT=ROOT/'results/study'
CLEAN=ROOT/'data/study/clean'
months=flight_months()
manifest=json.loads((CLEAN/'manifest.json').read_text())
assert manifest['config']['months']==[list(m) for m in months]
for section in ['inputs','outputs']:
 for name,digest in manifest[section].items():
  assert Path(name).is_file() and sha256(Path(name))==digest, name
for (y,m),digest in bts_hashes().items():
 assert sha256(ROOT/f'data/flights/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{y}_{m}.zip')==digest
legs=pl.read_parquet(ROOT/'data/study/interim/pit_legs.parquet')
df=pl.read_parquet(CLEAN/'pit_departures.parquet')
check_legs(legs)
check_departures(df)
assert len(df.columns)==66
assert set(df['ym'].unique())=={f'{y}-{m:02d}' for y,m in months}
assert df['FlightDate'].min().isoformat()=='2023-01-01'
assert df['FlightDate'].max().isoformat()=='2025-12-31'
source_types=pipeline.BTS_COLS
keys=['FlightDate','Reporting_Airline','Flight_Number_Reporting_Airline','Origin','Dest','CRSDepTime']
monthly=[]; parts={0:[],1:[]}; monthly_paths=[]; schema=None
for y,m in months:
 row={'ym':f'{y}-{m:02d}'}
 for status,partition in [(0,'departures'),(1,'cancellations')]:
  path=ROOT/f'data/flights/processed/pit_{partition}_{y}_{m:02d}.parquet'
  monthly_paths.append(path)
  frame=pl.read_parquet(path)
  if schema is None: schema=frame.schema
  assert frame.schema==schema, path
  assert len(frame.columns)==111
  assert frame['Cancelled'].eq(status).all()
  assert frame['Origin'].eq('PIT').all()
  assert frame['FlightDate'].dt.year().eq(y).all() and frame['FlightDate'].dt.month().eq(m).all()
  row[partition]=frame.height
  if status==0:
   assert frame['DepDel15'].null_count()==0
   assert frame['DepDel15'].is_in([0,1]).all()
   assert frame['DepDel15'].eq((frame['DepDelay']>=15).cast(pl.Int8)).all()
   row['delayed']=int(frame['DepDel15'].sum())
  else: row['cancellations_with_labels']=frame['DepDel15'].is_not_null().sum()
  parts[status].append(frame.select([pl.col(c).cast(dtype) for c,dtype in source_types.items()]))
 monthly.append(row)
for status in [0,1]:
 actual=pl.concat(parts[status]).sort(keys)
 expected=legs.filter((pl.col('Origin')=='PIT') & (pl.col('Cancelled')==status)).select(list(source_types)).sort(keys)
 assert actual.equals(expected), f'Monthly/source reconciliation failed: {status}'
assert df.select(list(source_types)).sort(keys).equals(pl.concat(parts[0]).sort(keys))
pl.DataFrame(monthly).write_csv(OUT/'coverage_monthly.csv')
weather=[]; wx_parts=[]
for year in [2023,2024,2025]:
 path=verify_weather(year)
 record=json.loads(path.with_suffix('.json').read_text())
 for name,digest in record['outputs'].items(): assert sha256(Path(name))==digest
 raw=pl.read_csv(path,infer_schema=False)
 wx=pipeline.normalize_weather(raw,conflict_report=OUT/f'weather_conflicts_{year}.csv')
 wx_parts.append(wx)
 assert set(wx['wx_time'].dt.year().unique())=={year}
 start=datetime(year,1,1,tzinfo=UTC); end=datetime(year+1,1,1,tzinfo=UTC)
 hours=int((end-start).total_seconds()/3600)
 observed=set(wx['wx_time'].dt.truncate('1h').to_list())
 missing=[(start+timedelta(hours=i)).isoformat() for i in range(hours) if start+timedelta(hours=i) not in observed]
 weather.append({'year':year,'raw_reports':raw.height,'usable_reports':wx.height,
                 'quarantined_rows':raw.height-wx.height,'expected_hours':hours,'hours_with_report':len(observed),
                 'missing_hours':missing,'first_report':wx['wx_time'].min().isoformat(),'last_report':wx['wx_time'].max().isoformat()})
wx=pl.concat(wx_parts)
# Independently verify the chosen report's availability and freshness using SQL.
import duckdb
with duckdb.connect() as con:
 con.register('targets',df.to_arrow()); con.register('wx',wx.to_arrow())
 lag=manifest['config']['weather_availability_lag_minutes_assumed']
 mismatches=con.execute(f'''SELECT count(*) FROM targets d LEFT JOIN LATERAL
  (SELECT w.wx_time FROM wx w WHERE w.wx_time + INTERVAL '{lag} minutes' < d.cutoff_utc
   AND w.wx_time >= d.cutoff_utc - INTERVAL 180 MINUTES ORDER BY w.wx_time DESC LIMIT 1) x ON true
  WHERE d.wx_time IS DISTINCT FROM x.wx_time''').fetchone()[0]
 assert mismatches==0, mismatches
# Load allowlists through AST; avoid starting MLflow for a data-only audit.
import ast
module=ast.parse((ROOT/'src/toolchainproj/study/evaluate.py').read_text())
tiers=ast.literal_eval(next(n.value for n in module.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='TIERS' for t in n.targets)))
features=tiers['t1_schedule']+tiers['t2_pit_today']+tiers['t4_weather']
assert len(features)==26 and not any(c.startswith('leak_') or c.startswith('in_') for c in features)
missingness=[]
for ym in sorted(df['ym'].unique()):
 group=df.filter(pl.col('ym')==ym)
 for c in features:
  missingness.append({'ym':ym,'feature':c,'rows':group.height,'missing':group[c].null_count(),
                      'missing_fraction':group[c].null_count()/group.height})
pl.DataFrame(missingness).write_csv(OUT/'feature_missingness_monthly.csv')
assert not any(df[c].null_count()==df.height for c in features)
audit=pl.read_csv(OUT/'hand_check.csv')
assert audit.height==20 and audit['fields_checked'].eq(37).all()
assert audit['mismatches'].fill_null('').eq('').all() and audit['DepDel15_matches_raw'].all()
fold=pl.read_parquet(OUT/'first_fold/predictions.parquet')
assert set(fold['ym'])=={'2024-01'}
assert fold.height==df.filter(pl.col('ym')=='2024-01').height
pred_cols=['baseline']+[c for c in fold.columns if '__' in c]
assert len(pred_cols)==7
for c in pred_cols: assert fold[c].is_finite().all() and fold[c].is_between(0,1).all()
counts=pl.read_csv(OUT/'counts.csv')
source_counts=counts.filter(pl.col('step').str.contains(r'^\d{4}-\d{2} nationwide$'))
assert source_counts.height==36
national_rows=int(source_counts['rows'].sum())
assert national_rows==counts.filter(pl.col('step')=='BTS nationwide rows')['rows'][0]
summary={'status':'ready_for_offline_temporal_modelling_with_documented_assumptions',
 'months':36,'monthly_files':72,'monthly_schema_columns':111,'study_schema_columns':66,
 'nationwide_source_rows':national_rows,'pit_touching_legs':legs.height,'pit_arrivals':legs.filter(pl.col('Dest')=='PIT').height,
 'operated_targets':df.height,'cancelled_departures':sum(r['cancellations'] for r in monthly),
 'cancelled_with_labels':sum(r['cancellations_with_labels'] for r in monthly),
 'delayed_targets':int(df['DepDel15'].sum()),'delay_fraction':df['DepDel15'].mean(),
 'date_min':df['FlightDate'].min().isoformat(),'date_max':df['FlightDate'].max().isoformat(),
 'arrival_clock_mismatches_all_legs':legs['arrival_clock_mismatch'].sum(),
 'arrival_clock_mismatches_targets':df['arrival_clock_mismatch'].sum(),
 'missing_target_labels':df['DepDel15'].null_count(),'missing_tail_targets':df['Tail_Number'].null_count(),
 'no_inbound_match':df['no_inbound_leg'].sum(),
 'weather':weather,'matched_weather_targets':df['wx_time'].is_not_null().sum(),
 'unmatched_weather_targets':df['wx_time'].null_count(),
 'weather_join_mismatches':mismatches,'max_weather_age_minutes':df['wx_age_minutes'].max(),
 'default_predictors':features,'feature_missing_counts':{c:df[c].null_count() for c in features},
 'independent_audit':{'flights':20,'fields_per_flight':37,'mismatches':0},
 'first_fold':{'test_month':'2024-01','test_rows':fold.height,'probability_columns':pred_cols,
               'train_months':json.loads((OUT/'first_fold/evaluation_manifest.json').read_text())['config']['folds'][0]['train_months']},
 'limits':['weather lag10m assumed, publication unverified','retrospective BTS schedule/event availability',
           'inbound tier opt-in due to final tail assignment',f'{legs["arrival_clock_mismatch"].sum()} inconsistent arrivals excluded from inbound candidates, targets retained',
           'no pre-period buffer','missing feature values intentionally retained; fit preprocessing on train only',
           'one temporal fold executed, not a complete 24-fold performance study']}
(OUT/'readiness.json').write_text(json.dumps(summary,indent=2)+'\n')
write_manifest(OUT/'readiness_manifest.json',[CLEAN/'manifest.json',Path(__file__).resolve(),OUT/'hand_check.csv',OUT/'first_fold/evaluation_manifest.json'],
 {'status':summary['status'],'period':'2023-01..2025-12'},
 monthly_paths+[CLEAN/'pit_departures.parquet',OUT/'readiness.json',OUT/'coverage_monthly.csv',OUT/'feature_missingness_monthly.csv'])
print(json.dumps(summary,indent=2))
