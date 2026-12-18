"""Approved dashboard semantics and metadata-only native widget navigation."""
import json
import copy
import hashlib
from datetime import UTC, datetime, timedelta
from importlib import import_module

import pytest

m = import_module('fabricops_kit.widgets.widget_operations_dashboard')
NOW = datetime(2026,12,10,12,tzinfo=UTC)
FILTERS = dict(start=NOW-timedelta(days=7),end=NOW+timedelta(days=1),workspace_id='',pipeline_id='',timezone_name='UTC')


def _operation(role='source', *, count=120, kind='TABLE', status='succeeded'):
    return {'operation_key': role + ':orders', 'table_id': 'file:orders' if kind == 'FILE' else 'orders', 'asset_type': kind,
            'asset_workspace_id': 'asset-space', 'pipeline_role': role, 'status': status,
            'destination': {'item_id': 'lakehouse', 'kind': 'Lakehouse', 'schema': 'demo', 'table_name': 'orders'},
            'source_assets': [], 'stages': [], 'read_mode': 'full' if role == 'source' else None,
            'write_mode': 'scd1' if role == 'target' else None,
            'started_at': (NOW - timedelta(seconds=10)).isoformat(), 'completed_at': NOW.isoformat(),
            'metrics': {'rows_read': count} if role == 'source' else {'input_rows': count, 'rows_committed': 0},
            'contract_id': 'contract-orders', 'contract_version': 2, 'payload_sha256': 'abc'}

@pytest.fixture
def metadata_frames(spark_session, monkeypatch):
    """Use current physical schemas and in-memory data at the public read boundary."""
    from pyspark.sql.types import StructType
    from fabricops_kit.config.metadata_schemas import metadata_table_schema_registry
    spark = spark_session
    schemas = metadata_table_schema_registry()
    frames = {}
    def make(table, records, columns):
        selected = StructType([f for f in schemas[table].fields if f.name in columns])
        frames[table] = spark.createDataFrame(records, selected)
        return frames[table]
    def read(table, **kwargs):
        assert kwargs['store'] == 'Metadata'
        assert kwargs['schema'] in {'custom_engineering', 'custom_governance'}
        return frames[table]
    monkeypatch.setattr(m, 'read_lakehouse_table', read)
    return make, frames


def _sized(role='source', value=10):
    op=_operation(role)
    op['metrics'].update({('read_bytes' if role=='source' else 'write_bytes'):value,
        'byte_measurement_source':'native_fixture','byte_measurement_scope':'selected_data_files'})
    return op


def _record(run_id='r',pipeline='p',workspace='w',*,age=0,status='ungoverned_completed',ops=None,committed=None):
    start=NOW-timedelta(days=age)
    return dict(run_id=run_id,pipeline_id=pipeline,workspace_id=workspace,started_at=start,completed_at=start+timedelta(seconds=30) if status!='incomplete' else None,
        status=status,boundary_completed=status=='ungoverned_completed',execution_mode='ungoverned',pipeline_version=None,run_schema_version=4,
        _notebook_name='Orders',_workspace_name='Engineering',_committed_at=committed or start+timedelta(seconds=31),
        operations=json.dumps(ops if ops is not None else [_sized(),_sized('target',20)]),failures='[]',profiling='[]')


def test_byte_metrics_do_not_guess_or_substitute_legacy_target_size():
    """Keep missing bytes absent and accept an explicitly measured zero."""
    assert m._byte_pair(json.dumps([_sized(),_sized('target',20)]),4)==(10,20)
    assert m._byte_pair(json.dumps([_sized(value=0),_sized('target',0)]),4)==(0,0)
    old=_operation('target');old['metrics']['output_bytes']=123456
    assert m._byte_pair(json.dumps([_sized(),old]),4)==(10,None)
    assert m._byte_pair(None,4)==(None,None)
    assert m._byte_pair('[]',4)==(None,None)
    assert m._duration(3898)=='1 hr 4 min 58 sec'
    assert m._duration(0)=='Under 1 second' and m._bytes(None)=='—'


@pytest.mark.parametrize('kwargs',[{'days':0},{'days':True},{'days':91},{'row_limit':0},{'row_limit':101},{'workspace_id':12}])
def test_invalid_parameters_do_not_access_notebook_metadata(kwargs):
    """Reject invalid public arguments before starting the notebook flow."""
    with pytest.raises(ValueError):m.widget_operations_dashboard(**kwargs)


@pytest.mark.spark
def test_period_latest_success_bytes_daily_counts_and_workspace_health(metadata_frames,monkeypatch):
    """Reruns never inflate bytes; latest missing measurements never fall back."""
    make,_=metadata_frames
    records=[_record(f'r{i}',committed=NOW+timedelta(seconds=i)) for i in range(100)]
    records += [_record('failed',status='failed',committed=NOW+timedelta(seconds=200)),
        _record('q-old','q',age=1,ops=[_sized(value=1_000_000_000),_sized('target',0)]),
        _record('q-new','q',ops=[_sized(value=None),_sized('target',20)]),
        _record('only-fail','f',status='incomplete'),_record('other','p','other',ops=[_sized(value=0),_sized('target',0)])]
    make('METADATA_PIPELINE_RUN',records,(*m._RUN_COLUMNS,'operations','failures','profiling'))
    read=m.read_lakehouse_table;calls=[]
    def counted(table,**kwargs):calls.append(table);return read(table,**kwargs)
    monkeypatch.setattr(m,'read_lakehouse_table',counted)
    ctx={'config':{'engineering_metadata_schema':'custom_engineering','governance_metadata_schema':'custom_governance'},'_dashboard_read_plans':{}}
    m._load_names(ctx)
    data=m._load_overview(ctx,FILTERS,1,selected_day=NOW.date())
    assert data['totals']=={'pipelines':4,'successful':3,'measured':2,'read_bytes':10,'write_bytes':20}
    byday={r['day']:r for r in data['days']}
    assert byday[NOW.date()]['counts']==[2,0,0,0]
    assert byday[(NOW-timedelta(days=1)).date()]['counts']==[0,0,1,0]
    assert data['days'][0]['day']>data['days'][-1]['day']
    groups={r['workspace_id']:r for r in data['workspaces']}
    assert groups['w']['pipelines']==3 and groups['w']['failing']==2 and groups['w']['passing']==1
    assert groups['other']['passing']==1
    assert data['pipelines']['truncated'] and data['pipelines']['rows'][0]['run_id']=='failed'
    assert 'operations' not in data['pipelines']['rows'][0]
    empty=m._load_overview(ctx,{**FILTERS,'workspace_id':'absent'},10)
    assert empty['totals']['pipelines']==0 and empty['totals']['read_bytes'] is None
    assert all(r['total']==0 for r in empty['days'])
    assert calls==['METADATA_PIPELINE_RUN']


@pytest.mark.spark
def test_commit_ordering_and_timezone_do_not_depend_on_spark_session(metadata_frames,spark_session):
    """Newest metadata commit wins even when its Run started earlier."""
    make,_=metadata_frames
    older=_record('older',age=1,committed=NOW+timedelta(seconds=100))
    newer=_record('newer',status='failed',committed=NOW)
    make('METADATA_PIPELINE_RUN',[older,newer],(*m._RUN_COLUMNS,'operations','failures','profiling'))
    from pyspark.sql import functions as F
    context={'config':{'engineering_metadata_schema':'custom_engineering','governance_metadata_schema':'custom_governance'}}
    prior=spark_session.conf.get('spark.sql.session.timeZone')
    spark_session.conf.set('spark.sql.session.timeZone','Pacific/Honolulu')
    try:
        row=m._latest(m._runs(context,**FILTERS)).select('run_id').first()
        assert row['run_id']=='older'
        day=spark_session.createDataFrame([{'stamp':datetime(2026,12,10,23,tzinfo=UTC)}]).select(m._local_day('stamp','Asia/Singapore').alias('day')).first()['day']
        assert day=='2026-12-11'
        assert spark_session.conf.get('spark.sql.session.timeZone')=='Pacific/Honolulu'
        loaded=m._load_pipeline(context,FILTERS,'w','p',1)
        assert loaded['runs']['rows'][0]['run_id']=='older'
        names=m._load_names(context);assert names[0]['_notebook_name']=='Orders'
        search=m._load_search(context,FILTERS,limit=1)
        assert not search['truncated'] and any(r['operation_key'] for r in search['rows'])
        run=m._load_run(context,'older','w');assert run['operations'][0]['table_id']=='orders'
    finally:spark_session.conf.set('spark.sql.session.timeZone',prior)


@pytest.mark.spark
def test_exact_contract_guardrails_profile_and_historical_fallback(metadata_frames):
    """Match physical identity, immutable Contract hash and operation association."""
    make,frames=metadata_frames
    asset=dict(asset_workspace_id='asset-space',table_id='orders',asset_type='TABLE')
    op=_operation();op['payload_sha256']=''
    payload={'table':{'columns':[{'column_id':'id','column_name':'id','data_type':'int'}]},'enrichment':{'table':[],'columns':[]},
        'guardrails':[{'guardrail_rule_id':'g','guardrail_version':1,'rule_type':'not_null','rule_parameters':{'column':'id'}}]}
    raw=json.dumps(payload);op['payload_sha256']=hashlib.sha256(raw.encode()).hexdigest()
    make('METADATA_DATA_CONTRACT',[{**asset,'contract_id':op['contract_id'],'contract_version':2,'status':'frozen','contract_payload_json':raw}],(*m._ASSET_KEY,'contract_id','contract_version','status','contract_payload_json'))
    profile_cols=(*m._ASSET_KEY,'profile_snapshot_id','run_id','pipeline_role','column_name','data_type','row_count','null_percent','distinct_count','mean_value','min_value','max_value','profile_scope','profiling_max_rows','_committed_at')
    make('METADATA_DATA_PROFILED',[{**asset,'profile_snapshot_id':'selected','run_id':'r','pipeline_role':'source','column_name':'id','_committed_at':NOW-timedelta(days=1)},
        {**asset,'profile_snapshot_id':'write','run_id':'r','pipeline_role':'target','column_name':'id','_committed_at':NOW},
        {**asset,'profile_snapshot_id':'newer','run_id':'other','pipeline_role':'source','column_name':'id','_committed_at':NOW}],profile_cols)
    cols=(*m._ASSET_KEY,'run_id','execution_workspace_id','contract_id','contract_version','guardrail_result_id','guardrail_rule_id','guardrail_version','status','can_continue','action','reason','result_payload_json','_committed_at')
    base={**asset,'run_id':'r','execution_workspace_id':'w','contract_id':op['contract_id'],'contract_version':2,'guardrail_result_id':'result','guardrail_rule_id':'g','guardrail_version':1,'status':'passed','can_continue':True,'_committed_at':NOW}
    make('METADATA_GUARDRAIL_RESULTS',[{**base,'result_payload_json':json.dumps({'expected':0,'observed':0,'operation_key':op['operation_key']})},
        {**base,'execution_workspace_id':'foreign','guardrail_result_id':'foreign','result_payload_json':'{}'}],cols)
    ctx={'config':{'engineering_metadata_schema':'custom_engineering','governance_metadata_schema':'custom_governance'}}
    run={'run_id':'r','workspace_id':'w','operations':[op,_operation('target')]}
    loaded=m._load_details(ctx,run,op)
    assert loaded['contract']==payload and loaded['profile']['rows'][0]['profile_snapshot_id']=='selected'
    assert len(loaded['guardrails']['rows'])==1
    assert 'Continue' in m._render_guardrails(loaded)
    fallback=m._load_profile(ctx,asset,'no-match','source');assert fallback['rows'][0]['profile_snapshot_id']=='newer'
    written=m._load_details(ctx,run,run['operations'][1])
    assert written['profile']['rows'][0]['profile_snapshot_id']=='write'
    assert not m._load_profile(ctx,asset,'r','unrecorded-role')['rows']
    historical=m._load_profile(ctx,asset,'historical','source',NOW-timedelta(hours=12))
    assert historical['rows'][0]['profile_snapshot_id']=='selected'  # Never borrow a future snapshot.
    damaged={**op,'payload_sha256':'wrong'}
    assert m._load_details(ctx,run,damaged)['contract'] is None
    from pyspark.sql import functions as F
    frames['METADATA_GUARDRAIL_RESULTS']=frames['METADATA_GUARDRAIL_RESULTS'].withColumn('result_payload_json',F.lit('{}'))
    ambiguous=m._load_details(ctx,run,op)
    assert not ambiguous['guardrails']['rows'] and 'historical Guardrail operation association' in ambiguous['unavailable']


def _snapshot(filters):
    row={**_record(), 'started_at':NOW.timestamp(),'completed_at':NOW.timestamp()+30,'_committed_at':NOW.timestamp()+31,
         'outcome':'Passing','duration_seconds':30,'tables_read':1,'tables_written':1,'files_read':0,'files_written':0,'bytes':{'read':10,'write':20}}
    return {'totals':dict(pipelines=1,successful=1,measured=1,read_bytes=10,write_bytes=20),
        'days':[{'day':NOW.date(),'counts':[1,0,0,0],'total':1}],'selected_day':NOW.date(),
        'pipelines':{'rows':[row],'truncated':False},'workspaces':[dict(workspace_id='w',_workspace_name='Engineering',pipelines=1,passing=1,failing=0)],'filters':filters,'page':0}


def test_native_navigation_table_drill_through_and_explicit_saved_sample(monkeypatch):
    """Keep context through history/Latest and do not load samples implicitly."""
    import ipywidgets as widgets
    from IPython import display as ip
    monkeypatch.setattr(ip,'display',lambda *a:None)
    monkeypatch.setattr(m,'_browser_support',lambda *a,**k:None)
    monkeypatch.setattr(m,'resolve_fabric_context',lambda **k:({'audit_timezone':'Asia/Singapore'},'governance',{}))
    names=[dict(workspace_id='w',pipeline_id='p',_workspace_name='Engineering',_notebook_name='Orders')]
    monkeypatch.setattr(m,'_load_names',lambda *a:names)
    seen=[]
    def overview(ctx,filters,*a,**kwargs):seen.append(filters);return _snapshot(filters)
    monkeypatch.setattr(m,'_load_overview',overview)
    queries=[]
    def search(ctx,filters,query=''):
        queries.append((filters,query))
        return {'rows':[{**names[0],'run_id':'r','operation_key':'source:orders','label':'demo.orders · Orders · Engineering'}],'truncated':False}
    monkeypatch.setattr(m,'_load_search',search)
    op=_sized();run={**_record(),'operations':[op,_sized('target',20)],'started_at':NOW.timestamp(),'completed_at':NOW.timestamp()+30,'_committed_at':NOW.timestamp()+31,'profiling':[],'failures':[]}
    monkeypatch.setattr(m,'_load_run',lambda *a:copy.deepcopy(run))
    def pipeline(ctx,filters,w,p,limit,page=0):
        return {'filters':{**filters,'workspace_id':w,'pipeline_id':p},'runs':{'rows':[{**run,'outcome':'Passing','duration_seconds':30}],'truncated':False},'history':[{'started_at':NOW.timestamp(),'duration_seconds':30,'run_id':'r'}]}
    monkeypatch.setattr(m,'_load_pipeline',pipeline)
    profile=dict(profile_snapshot_id='s',run_id='r',column_name='id',data_type='int',row_count=120,null_percent=0,distinct_count=120,mean_value=None,min_value='1',max_value='120',profile_scope='full_table',_committed_at=NOW.timestamp())
    details={'asset':{k:op[k] for k in m._ASSET_KEY},'operation':op,'contract':None,'guardrails':{'rows':[],'truncated':False},'profile':{'rows':[profile],'truncated':False},'unavailable':[]}
    monkeypatch.setattr(m,'_load_details',lambda *a:details)
    monkeypatch.setattr(m,'_load_run_evidence',lambda *a:[details,details])
    samples=[]
    monkeypatch.setattr(m,'get_spark_session',lambda **k:object())
    def sample(**kwargs):samples.append(kwargs);return {'capture_status':'captured','columns':[{'name':'id'}],'rows':[{'id':'<script>bad</script>'}],'captured_at':NOW,'profile_snapshot_id':'s'}
    monkeypatch.setattr(m,'load_profile_sample',sample)
    ui=m.widget_operations_dashboard(days=30);controls=ui['controls']
    def descendants(root):
        yield root
        for child in getattr(root,'children',()):yield from descendants(child)
    controls['tabs'].selected_index=2
    assert controls['inspector'].layout.display=='none' and ui['state']['run'] is None
    controls['back'].click();assert controls['tabs'].selected_index==0
    button=next(x for x in descendants(ui['widget']) if isinstance(x,widgets.Button) and x.description=='Orders')
    button.click();assert ui['state']['run']['run_id']=='r' and controls['tabs'].selected_index==1
    button=next(x for x in descendants(ui['widget']) if isinstance(x,widgets.Button) and x.description=='demo.orders')
    button.click();assert ui['state']['asset'] is details and not samples
    assert [controls['inspector'].get_title(i) for i in range(4)]==['Guardrails','Classification','Data profile','Sample']
    assert [controls['tabs'].get_title(i) for i in range(3)]==['Overview','Pipeline','Table details']
    assert controls['tabs'].selected_index==2 and controls['back'].description=='Back to pipeline'
    assert controls['inspector'] not in list(descendants(controls['tabs'].children[1]))
    assert controls['inspector'] in list(descendants(controls['tabs'].children[2]))
    selected_run=ui['state']['run'];selected_filters=ui['state']['filters']
    controls['back'].click()
    assert controls['tabs'].selected_index==1 and controls['back'].description=='Workspace overview'
    assert ui['state']['run'] is selected_run and ui['state']['filters'] is selected_filters
    assert ui['state']['asset'] is details
    controls['tabs'].selected_index=2
    controls['sample'].click();assert samples[0]['run_id']=='r' and samples[0]['profile_snapshot_id']=='s'
    assert samples[0]['require_latest'] is False
    rendered=''.join(x.value for x in descendants(ui['widget']) if isinstance(x,widgets.HTML))
    assert '&lt;script&gt;' in rendered and '<script>bad' not in rendered
    controls['start'].value=NOW.date()-timedelta(days=100)
    controls['latest'].click();assert controls['period'].value==30 and controls['tabs'].selected_index==1
    assert ui['state']['pipeline_row']['pipeline_id']=='p'
    controls['back'].click();assert controls['tabs'].selected_index==0
    controls['quick']['search'].value='demo.orders'
    controls['find'].click()
    assert queries[-1]==(ui['state']['filters'],'demo.orders')
    controls['quick']['search'].value='demo.orders · Orders · Engineering'
    assert controls['tabs'].selected_index==2 and ui['state']['asset'] is details
    controls['back'].click()
    monkeypatch.setattr(m,'_load_details',lambda *a:pytest.fail('Decoded Run evidence should be reused'))
    next(x for x in descendants(ui['widget']) if isinstance(x,widgets.Button) and x.description=='demo.orders').click()
    assert ui['state']['asset'] is details
    ui['refresh']()
    assert controls['tabs'].selected_index==1 and ui['state']['pipeline_row']['pipeline_id']=='p'
    assert ui['state']['asset'] is None and controls['inspector'].layout.display=='none'
    def failure(*a,**kwargs):raise RuntimeError('private storage token')
    monkeypatch.setattr(m,'_load_overview',failure)
    with pytest.raises(RuntimeError):ui['refresh']()
    assert ui['state']['snapshot'] is None and ui['state']['asset'] is None


@pytest.mark.parametrize('trigger', ['refresh', 'latest', 'period'])
def test_changed_scope_never_reopens_previous_pipeline(monkeypatch, trigger):
    """Orders → Invoices → apply must load Invoices, including reset/preset paths."""
    import ipywidgets as widgets
    from IPython import display as ip
    monkeypatch.setattr(ip,'display',lambda *a:None)
    monkeypatch.setattr(m,'_browser_support',lambda *a,**k:None)
    monkeypatch.setattr(m,'resolve_fabric_context',lambda **k:({'audit_timezone':'UTC'},'w',{}))
    names=[dict(workspace_id=w,pipeline_id=p,_workspace_name=w,_notebook_name=name)
           for w,p,name in [('w','p','Orders'),('w','q','Invoices'),('other','p','Orders')]]
    monkeypatch.setattr(m,'_load_names',lambda *a:names)
    monkeypatch.setattr(m,'_load_overview',lambda ctx,f,*a,**k:_snapshot(f))
    monkeypatch.setattr(m,'_load_search',lambda *a:{'rows':[],'truncated':False})
    loaded=[]
    def load_pipeline(ctx,filters,w,p,*a):
        loaded.append((w,p))
        return {'runs':{'rows':[],'truncated':False},'history':[]}
    monkeypatch.setattr(m,'_load_pipeline',load_pipeline)
    ui=m.widget_operations_dashboard();controls=ui['controls']
    def descendants(root):
        yield root
        for child in getattr(root,'children',()):yield from descendants(child)
    next(x for x in descendants(ui['widget']) if isinstance(x,widgets.Button) and x.description=='Orders').click()
    assert loaded[-1]==('w','p')
    controls['pipeline']['selector'].value=json.dumps(['w','q'])
    if trigger=='period':controls['period'].value=30
    else:controls[trigger].click()
    assert loaded[-1]==('w','q') and ui['state']['pipeline_row']['pipeline_id']=='q'
    assert ui['state']['filters']['pipeline_id']=='q'
    assert controls['tabs'].selected_index==1
    rendered=''.join(x.value for x in descendants(ui['widget']) if isinstance(x,widgets.HTML))
    assert '<h3>Invoices</h3>' in rendered
    assert 'Counts and Total include only successful pipelines' in rendered
    assert 'Incremental/query Reads may be unmeasured and excluded.' in rendered
    controls['workspace']['selector'].value='other'
    before=len(loaded)
    controls['refresh'].click()
    assert len(loaded)==before and controls['tabs'].selected_index==0
    assert ui['state']['pipeline_row'] is None


def test_dataset_classification_and_description_use_persisted_empty_column_id():
    """Dataset enrichments use '', while column enrichments use column IDs."""
    payload={'table':{'columns':[{'column_id':'id','column_name':'Customer ID'}]},'enrichment':{
        'table':[{'column_id':'','enrichment_type':'Classification','value':'Confidential'},
                 {'column_id':'','enrichment_type':'Description','value':'Customer records'}],
        'columns':[{'column_id':'id','enrichment_type':'Classification','value':'Restricted'},
                   {'column_id':'id','enrichment_type':'Description','value':'Customer identifier'}]},
        'sensitivity_assessment':{'history':[{'recommendations':{'dataset_classification':'Public',
            'dataset_rationale':'An earlier unapproved suggestion'}}]}}
    rendered=m._render_classification({'contract':payload,'operation':_operation()})
    assert '<td>Dataset</td><td>Confidential</td><td>Customer records</td>' in rendered
    assert '<td>Customer ID</td><td>Restricted</td><td>Customer identifier</td>' in rendered
    assert 'Verified as per Data Contract' in rendered
    assert 'Public' not in rendered and 'unapproved suggestion' not in rendered
    unverified=m._render_classification({'contract':None,'operation':_operation()})
    assert 'Unverified' in unverified and 'Confidential' not in unverified


def test_timing_popover_keeps_missing_and_overlapping_measurements_truthful():
    """Use actual pipeline elapsed as the bar denominator without reconciliation."""
    run={'started_at':0,'completed_at':5};op=_operation()
    html=m._timing_popover(op,run)
    assert '200%' in html and 'Stage timing not recorded' in html
    assert 'data-fo-close' in html and 'aria-controls' in html
    malicious=copy.deepcopy(op);malicious['destination']['table_name']='<img src=x>'
    assert '<img' not in m._text(m._asset_label(malicious))


def test_versioned_timing_roundtrip_preserves_old_run_field_absence():
    """Old JSON hashes keep absent extension fields; new summaries validate strictly."""
    old=_operation()
    old_decoded=m._operations({'operations':json.dumps([old]),'run_schema_version':4})[0]
    assert 'timing' not in old_decoded and 'read_bytes' not in old_decoded['metrics']
    timed=copy.deepcopy(old)
    timed['timing']={'version':1,'boundary':'accepted_operation_to_pre_persistence','duration_seconds':10.,'coverage':'complete',
        'phases':[dict(id=0,parent_id=None,name='READ',status='boundary_captured',start_seconds=0.,end_seconds=10.,inclusive_seconds=10.,exclusive_seconds=10.)]}
    decoded=m._operations({'operations':json.dumps([timed]),'run_schema_version':4})[0]
    assert decoded['timing']==timed['timing']
    timed['timing']['phases'][0]['parent_id']=0
    with pytest.raises(ValueError):m._operations({'operations':json.dumps([timed]),'run_schema_version':4})
    timed['timing']['phases'][0]['parent_id']=None;timed['timing']['version']=2
    with pytest.raises(ValueError):m._operations({'operations':json.dumps([timed]),'run_schema_version':4})


def test_timing_categories_inherit_main_activity_and_exclude_not_due_work():
    """A skipped profile's checks are supporting work; nested IO stays under Write."""
    op=_operation('target')
    def phase(i,parent,name,start,end,exclusive,status='completed'):
        return dict(id=i,parent_id=parent,name=name,start_seconds=float(start),end_seconds=float(end),
            inclusive_seconds=float(end-start),exclusive_seconds=float(exclusive),status=status)
    op['timing']=dict(version=1,boundary='accepted_operation_to_pre_persistence',duration_seconds=10.,coverage='complete',
        phases=[phase(0,None,'WRITE',0,10,1),phase(1,0,'Profile',0,3,0,'not_due'),
            phase(2,1,'Profiling history',0,3,3),phase(3,0,'Write',3,9,0),phase(4,3,'Delta publication',3,9,6)])
    html=m._timing_popover(op,{'started_at':0,'completed_at':20})
    assert 'Main activity: 6 sec' in html and 'Supporting activities: 4 sec' in html
    assert 'Profiling: 3 sec' not in html


@pytest.mark.spark
def test_workspace_failure_sort_precedes_pagination_and_preserves_other_slots(metadata_frames):
    """A failure beyond page one takes its workspace's first slot, without filtering."""
    make,_=metadata_frames
    records=[_record('new-pass','new','w1',committed=NOW+timedelta(seconds=100)),
        _record('other','p','w2',committed=NOW+timedelta(seconds=99)),
        _record('old-fail','old','w1',status='failed',committed=NOW+timedelta(seconds=1))]
    make('METADATA_PIPELINE_RUN',records,(*m._RUN_COLUMNS,'operations','failures','profiling'))
    ctx={'config':{'engineering_metadata_schema':'custom_engineering','governance_metadata_schema':'custom_governance'}}
    default=m._load_overview(ctx,FILTERS,2,selected_day=NOW.date())
    assert [r['run_id'] for r in default['pipelines']['rows']]==['new-pass','other']
    sorted_data=m._load_overview(ctx,FILTERS,2,selected_day=NOW.date(),workspace_sort={'w1':True})
    assert [r['run_id'] for r in sorted_data['pipelines']['rows']]==['old-fail','other']
    next_page=m._load_overview(ctx,FILTERS,2,page=1,selected_day=NOW.date(),workspace_sort={'w1':True})
    assert [r['run_id'] for r in next_page['pipelines']['rows']]==['new-pass']
    assert sorted_data['totals']==default['totals']
    assert '_global_slot' not in sorted_data['pipelines']['rows'][0]
    focused=m._load_overview(ctx,FILTERS,1,selected_day=NOW.date(),workspace_sort={'w1':True},focus_workspace='w2')
    assert focused['page']==1 and focused['pipelines']['rows'][0]['run_id']=='other'


@pytest.mark.spark
def test_failure_groups_count_latest_pipeline_once_before_pagination(metadata_frames):
    """Group latest unique failures across the entire workspace, not the page."""
    make,_=metadata_frames
    def failed(run,pipeline,code,**kwargs):
        return {**_record(run,pipeline,status='failed',**kwargs),'failures':json.dumps([{'code':code},{'code':'secondary'}])}
    records=[failed('old','p','old',committed=NOW),_record('pass','p',committed=NOW+timedelta(seconds=1)),
             failed('a','q','guardrail'),failed('b','r','guardrail'),_record('incomplete','s',status='incomplete'),
             failed('foreign','q','guardrail',workspace='other')]
    make('METADATA_PIPELINE_RUN',records,(*m._RUN_COLUMNS,'operations','failures','profiling'))
    ctx={'config':{'engineering_metadata_schema':'custom_engineering','governance_metadata_schema':'custom_governance'}}
    data=m._load_overview(ctx,FILTERS,1,selected_day=NOW.date())
    workspace=next(r for r in data['workspaces'] if r['workspace_id']=='w')
    assert workspace['failing']==3 and workspace['passing']==1
    assert {r['primary_reason']:r['count'] for r in workspace['failure_reasons']}=={'guardrail':2,'No recorded failure reason':1}


@pytest.mark.spark
def test_search_scope_and_query_precede_limits_without_rerun_crowding(metadata_frames):
    """Scope and table/name predicates precede ranking and bounded collection."""
    make,_=metadata_frames
    records=[_record(f'rerun-{i}',committed=NOW+timedelta(seconds=i)) for i in range(5)]
    invoices={**_record('invoice','q',age=1),'_notebook_name':'Invoices'}
    records += [invoices,{**invoices,'workspace_id':'foreign','run_id':'foreign','_committed_at':NOW+timedelta(seconds=100)}]
    make('METADATA_PIPELINE_RUN',records,(*m._RUN_COLUMNS,'operations','failures','profiling'))
    ctx={'config':{'engineering_metadata_schema':'custom_engineering','governance_metadata_schema':'custom_governance'}}
    filters={**FILTERS,'workspace_id':'w'}
    all_matches=m._load_search(ctx,filters,limit=2)
    assert {r['pipeline_id'] for r in all_matches['rows']}=={'p','q'}
    assert not all_matches['truncated']
    found=m._load_search(ctx,filters,limit=1,query='Invoices')
    assert {r['run_id'] for r in found['rows']}=={'invoice'}
    assert not found['truncated']
    tables=m._load_search(ctx,filters,query='demo.orders')
    assert all(r['operation_key'] for r in tables['rows']) and {r['pipeline_id'] for r in tables['rows']}=={'p','q'}


def test_run_aggregates_deduplicate_tables_and_disclose_partial_evidence():
    """Preserve conflicts, missing coverage and exclusive timing categories."""
    ops=[_operation(),_operation('target'),{**_operation(),'table_id':'another','operation_key':'source:another'}]
    def evidence(op,label,profile_run,counts):
        return {'operation':op,'contract':{'enrichment':{'table':[{'column_id':'','enrichment_type':'Classification','value':label}]},
            'guardrails':[{'guardrail_rule_id':f'g{i}','guardrail_version':1} for i in range(3)]},
            'profile':{'rows':[{'run_id':profile_run}] if profile_run else []},'guardrails':{'counts':counts}}
    data=[evidence(ops[0],'Internal','r',{'passed':1,'failed':1}),
          evidence(ops[1],'Confidential','old',{'passed':1}), evidence(ops[2],'Public',None,{})]
    ops[0]['timing']=dict(duration_seconds=10.,coverage='partial',phases=[
        dict(id=0,parent_id=None,name='READ',status='boundary_captured',exclusive_seconds=1.),
        dict(id=1,parent_id=0,name='Read',status='completed',exclusive_seconds=4.),
        dict(id=2,parent_id=0,name='Guardrails',status='completed',exclusive_seconds=2.),
        dict(id=3,parent_id=0,name='Profile',status='completed',exclusive_seconds=1.),
        dict(id=4,parent_id=3,name='Data sampling',status='completed',exclusive_seconds=1.)])
    run={'run_id':'r','operations':ops}
    result=m._run_aggregates(run,data)
    assert result['tables']==2 and result['classifications']=={'Conflicting: Confidential / Internal':1,'Public':1}
    assert result['profiling']=={'Selected Run profile':0,'Older profile':1,'No recorded profile':1}
    assert result['guardrails']=={'pass':2,'fail':1,'other':0,'operations':2,'unresolved':0,'missing':6}
    assert result['timings']=={'Data movement':4.,'Guardrails':2.,'Profiling':2.,'Supporting activities':1.}
    assert result['timed']==1 and result['partial']==1 and result['unallocated']==1.
    assert result['affected']==[0]
    rendered=m._render_run_aggregates(run,result)
    assert 'overlapping operations/phases' in rendered and 'outside accepted-operation boundaries' in rendered
    assert '1 of 3 operations' in rendered and 'least-covered participating role' in rendered
    ops[0].pop('timing')
    assert set(m._run_aggregates(run,data)['timings'].values())=={None}
    data[1]['contract']=None
    incomplete=m._run_aggregates(run,data)
    assert incomplete['guardrails']['unresolved']==1
    assert incomplete['classifications']=={'Unresolved Contract classification · Internal recorded':1,'Public':1}


@pytest.mark.spark
def test_operation_filter_precedes_guardrail_truncation_and_full_counts(metadata_frames,monkeypatch):
    """Newer Writes and retry rows cannot crowd a Read's rules out of its preview."""
    make,_=metadata_frames
    op=_operation();target=_operation('target')
    payload={'table':{'columns':[]},'enrichment':{},'guardrails':[
        {'guardrail_rule_id':f'g{i}','guardrail_version':1} for i in range(105)]}
    raw=json.dumps(payload)
    op['payload_sha256']=target['payload_sha256']=hashlib.sha256(raw.encode()).hexdigest()
    asset={k:op[k] for k in m._ASSET_KEY}
    make('METADATA_DATA_CONTRACT',[{**asset,'contract_id':op['contract_id'],'contract_version':2,'status':'frozen','contract_payload_json':raw}],m._CONTRACT_COLUMNS)
    make('METADATA_DATA_PROFILED',[],m._PROFILE_COLUMNS)
    base={**asset,'run_id':'r','execution_workspace_id':'w','contract_id':op['contract_id'],'contract_version':2,
          'guardrail_version':1,'status':'passed','can_continue':True,'_committed_at':NOW}
    records=[{**base,'guardrail_result_id':f'target-{i}','guardrail_rule_id':f'g{i}',
        'result_payload_json':json.dumps({'operation_key':target['operation_key']})} for i in range(105)]
    records += [{**base,'guardrail_result_id':f'read-{i}','guardrail_rule_id':f'g{i}','_committed_at':NOW-timedelta(seconds=1),
        'status':'failed' if i==104 else 'passed','result_payload_json':json.dumps({'operation_key':op['operation_key']})} for i in range(105)]
    records += [{**records[-1],'guardrail_result_id':'retry-old','status':'passed','_committed_at':NOW-timedelta(seconds=2)},
        {**records[-1],'guardrail_result_id':'foreign-rule','guardrail_rule_id':'not-in-contract'}]
    make('METADATA_GUARDRAIL_RESULTS',records,m._GUARDRAIL_COLUMNS)
    ctx={'config':{'engineering_metadata_schema':'custom_engineering','governance_metadata_schema':'custom_governance'}}
    read=m.read_lakehouse_table;calls=[]
    def counted(table,**kwargs):calls.append(table);return read(table,**kwargs)
    monkeypatch.setattr(m,'read_lakehouse_table',counted)
    run={'run_id':'r','workspace_id':'w','operations':[op,target]}
    evidence=m._load_run_evidence(ctx,run)
    assert sorted(calls)==sorted(['METADATA_DATA_CONTRACT','METADATA_DATA_PROFILED','METADATA_GUARDRAIL_RESULTS'])
    assert evidence[0]['guardrails']['truncated'] and len(evidence[0]['guardrails']['rows'])==100
    assert all(r['payload']['operation_key']==op['operation_key'] for r in evidence[0]['guardrails']['rows'])
    assert evidence[0]['guardrails']['counts']=={'passed':104,'failed':1}
    assert evidence[0]['guardrails']['rows'][0]['status']=='failed'
    assert evidence[1]['guardrails']['counts']=={'passed':105}
