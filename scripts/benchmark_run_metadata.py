"""Compare skipped-profiling persistence with a baseline; simulated I/O only.

Run from the repository root with PYTHONPATH=src. No Fabric connection is used.
"""
import argparse
import ast
import json
import statistics
import subprocess
import time
from types import SimpleNamespace
from unittest.mock import patch

from fabricops_kit.pipeline import shared


def main():
    """Measure Python plus explicitly simulated persistence latency and call counts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', default='92c5c2b43a8939cd465f646d6c619d50da2a29ac')
    parser.add_argument('--iterations', type=int, default=20)
    parser.add_argument('--latency-ms', type=float, default=1)
    parser.add_argument('--observations', type=int, default=10)
    args = parser.parse_args()
    source = subprocess.check_output(['git', 'show', args.baseline + ':src/fabricops_kit/pipeline/shared.py'], text=True)
    node = next(node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef) and node.name == 'skip_table_profiling')
    namespace = dict(vars(shared))
    exec(compile(ast.Module(body=[node], type_ignores=[]), '<baseline>', 'exec'), namespace)
    output = {'environment': 'mocked persistence; not Spark, Delta or Fabric measurements', 'simulated_commit_ms': args.latency_ms}
    for label, function in [('before', namespace['skip_table_profiling']), ('after', shared.skip_table_profiling)]:
        calls, elapsed = [], []
        for _ in range(args.iterations):
            committed = []
            def persist(plan, **kwargs):
                committed.append(len(plan.evidence['profiling']))
                time.sleep(max(0, args.latency_ms) / 1000)
            plan = SimpleNamespace(evidence={}, plan_id='benchmark')
            with patch.object(shared, 'persist_pipeline_run', persist), patch.object(shared, 'profiling_context_key', return_value=('key', {})), patch.object(shared, '_table_assessment_reference', return_value={}):
                # The baseline's direct lookups use its isolated globals.
                namespace.update(persist_pipeline_run=persist, profiling_context_key=shared.profiling_context_key, _table_assessment_reference=shared._table_assessment_reference)
                started = time.perf_counter()
                function('table', 'write', 'disabled', context={'execution_plan': plan})
                elapsed.append(time.perf_counter() - started)
            calls.append(len(committed))
        output[label] = {'persistence_invocations_per_operation': statistics.median(calls), 'median_seconds': statistics.median(elapsed)}
    output['inactive_operation'] = {}
    for coalesce in (False, True):
        calls, elapsed = [], []
        for _ in range(args.iterations):
            committed = []
            def persist(plan, **kwargs):
                committed.append(len(plan.evidence.get('profiling', [])))
                time.sleep(max(0, args.latency_ms) / 1000)
            plan = SimpleNamespace(evidence={}, plan_id='benchmark')
            with patch.object(shared, 'persist_pipeline_run', persist), patch.object(shared, 'profiling_context_key', return_value=('key', {})), patch.object(shared, '_table_assessment_reference', return_value={}):
                started = time.perf_counter()
                persist(plan)  # Mandatory operation start.
                token = shared._PIPELINE_OPERATION.set(plan if coalesce else None)
                try:
                    shared.skip_table_profiling('table', 'read', 'disabled', context={'execution_plan': plan},
                        selected_activities=('grain', 'frequency'))
                    shared.record_profiling_outcome({'activity': 'standard', 'status': 'skipped',
                        'reason': 'interval_not_elapsed'}, context={'execution_plan': plan})
                    persist(plan)  # Mandatory operation completion, including all decisions.
                finally:
                    shared._PIPELINE_OPERATION.reset(token)
                elapsed.append(time.perf_counter() - started)
                assert committed[-1] == 3
            calls.append(len(committed))
        output['inactive_operation']['coalesced' if coalesce else 'uncoalesced'] = {
            'persistence_invocations_per_operation': statistics.median(calls),
            'median_seconds': statistics.median(elapsed)}
    output['catalogue_observations'] = {}
    for batched in (False, True):
        calls, elapsed = [], []
        for _ in range(args.iterations):
            committed = []
            def merge(rows, **kwargs):
                committed.append(len(rows))
                time.sleep(max(0, args.latency_ms) / 1000)
            plan = SimpleNamespace(evidence={}, plan_id='benchmark', permits_persistence=True, runtime_context={})
            with patch.object(shared, 'merge_catalogue_assets', merge), patch.object(shared, 'get_spark_session', return_value=object()):
                started = time.perf_counter()
                token = shared._PIPELINE_OPERATION.set(plan if batched else None)
                try:
                    for index in range(max(1, args.observations)):
                        shared.record_table_observation({'asset_workspace_id': 'workspace',
                            'table_id': f'table{index}', 'asset_type': 'TABLE'},
                            context={'execution_plan': plan}, spark_session=None)
                    shared.sync_pipeline_catalogue(plan)
                finally:
                    shared._PIPELINE_OPERATION.reset(token)
                elapsed.append(time.perf_counter() - started)
                assert sum(committed) == max(1, args.observations)
            calls.append(len(committed))
        output['catalogue_observations']['finalization_batch' if batched else 'per_read'] = {
            'simulated_merge_invocations': statistics.median(calls), 'median_seconds': statistics.median(elapsed)}
    print(json.dumps(output, indent=2))


if __name__ == '__main__':
    main()
