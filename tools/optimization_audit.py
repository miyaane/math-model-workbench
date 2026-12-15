"""Audit declared adoption gates and validation reuse, without selecting models."""
import hashlib
from pathlib import Path


def audit_optimization(root, manifest, mapping=None):
    from workbench import load_json, project_file, read_results
    root = root.resolve()
    runs = read_results(root, manifest)
    sources, issues, rounds = {}, [], []

    def remember(path):
        sources[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()

    def issue(level, code, detail, run=None):
        issues.append(dict(level=level, code=code, run_id=run, detail=detail))

    def gates(data, label):
        if not isinstance(data, dict) or not data:
            raise ValueError(f'{label}: nonempty gate object required')
        if 'checks' in data or 'admissible' in data:
            checks, decision = data.get('checks'), data.get('admissible')
            if not isinstance(checks, dict) or not checks or any(type(v) is not bool for v in checks.values()) or type(decision) is not bool:
                raise ValueError(f'{label}: nonempty boolean checks and boolean admissible required')
            return [(label, checks, decision)]
        result = []
        for name, value in data.items():
            result.extend(gates(value, label+'/'+name))
        return result

    remember(manifest)
    registered = {project_file(root, name): record for name, record in runs}
    by_run = {}
    validation = {}
    for name, record in runs:
        remember(project_file(root, name))
        artifact_paths = {project_file(root, v) for v in record['artifacts']}
        expected = (root/name).parent/'adoption_gate.json'
        if expected.is_file() and expected.resolve() not in artifact_paths:
            issue('error', 'gate_not_registered', 'adoption_gate.json exists but is absent from result artifacts', record['run_id'])
        gate_files = [p for p in artifact_paths if p.name == 'adoption_gate.json']
        if not gate_files:
            continue
        decisions = []
        for path in sorted(gate_files):
            remember(path)
            for label, checks, decision in gates(load_json(path), path.relative_to(root).as_posix()):
                if decision != all(checks.values()):
                    issue('error', 'gate_decision_mismatch', label, record['run_id'])
                decisions.append({'gate': label, 'admissible': decision, 'failed_checks': [k for k, v in checks.items() if not v]})
        if record['status'] != 'success' and any(d['admissible'] for d in decisions):
            issue('error', 'unsuccessful_run_admissible', 'Failed/unverified experiment cannot be an admissible completed candidate', record['run_id'])
        plan = (root/name).parent/'frozen_plan.md'
        if plan.is_file():
            remember(plan)
        else:
            issue('warning', 'frozen_plan_missing', 'Gate exists without conventional frozen_plan.md; planning chronology needs manual review', record['run_id'])
        fold_refs = []
        for value in record['inputs']:
            path = project_file(root, value)
            if path.name == 'folds.json':
                remember(path)
                sha = sources[path.relative_to(root).as_posix()]
                fold_refs.append({'path': value, 'sha256': sha})
                item = validation.setdefault(sha, {'sha256': sha, 'paths': set(), 'run_ids': set()})
                item['paths'].add(value)
                item['run_ids'].add(record['run_id'])
        entry = {'run_id': record['run_id'], 'result': name, 'execution_status': record['status'],
                 'candidates': decisions, 'all_declared_candidates_rejected': not any(d['admissible'] for d in decisions),
                 'frozen_plan_present': plan.is_file(), 'validation_inputs': fold_refs}
        rounds.append(entry)
        by_run[project_file(root, name)] = entry
    alias_checks = []
    if mapping is not None:
        remember(mapping)
        data = load_json(mapping)
        selections = data.get('selections') if isinstance(data, dict) else None
        if not isinstance(selections, dict):
            raise ValueError('adopted mapping needs selections object')
        for alias, selection in selections.items():
            if not isinstance(selection, dict):
                raise ValueError('selection must be an object')
            result = project_file(root, selection.get('run'))
            if result not in registered:
                issue('error', 'alias_run_unregistered', alias)
                continue
            role = selection.get('role', 'unspecified')
            if role not in ['unspecified', 'adopted', 'comparison', 'diagnostic']:
                raise ValueError('selection role must be adopted/comparison/diagnostic when supplied')
            rejected = result in by_run and by_run[result]['all_declared_candidates_rejected']
            if rejected and role not in ['comparison', 'diagnostic']:
                issue('error', 'rejected_candidate_alias', f'{alias}: rejected-candidate evidence needs explicit comparison/diagnostic role, not adoption')
            elif result in by_run and role == 'adopted' and len(by_run[result]['candidates']) > 1:
                issue('warning', 'multi_candidate_alias_needs_review', f'{alias}: alias does not identify which of multiple gate branches is used')
            alias_checks.append({'alias': alias, 'run_id': registered[result]['run_id'], 'role': role,
                                 'points_to_all_rejected_run': rejected})
    else:
        issue('warning', 'adoption_mapping_missing', 'No mapping supplied/found; cannot check rejected candidate adoption aliases')
    groups = []
    for item in validation.values():
        item = {'sha256': item['sha256'], 'paths': sorted(item['paths']), 'run_ids': sorted(item['run_ids'])}
        groups.append(item)
        if len(item['run_ids']) > 1:
            issue('warning', 'validation_reused', f'{len(item["run_ids"])} gated runs share identical folds evidence. Repeated evaluation is adaptive evidence, not fresh external confirmation.')
    return {'workflow_check_type': 'optimization_audit',
            'checker_source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'status': 'failed' if any(i['level'] == 'error' for i in issues) else 'records_consistent',
            'registered_runs': len(runs), 'gated_rounds': len(rounds), 'runs_without_supported_gate': len(runs)-len(rounds),
            'declared_candidate_count': sum(len(r['candidates']) for r in rounds),
            'rounds': rounds, 'validation_groups': groups, 'alias_checks': alias_checks,
            'issues': issues, 'sources_sha256': sources,
            'scope': 'Checks declared boolean gate consistency, registered artifacts, aliases and exact folds-file reuse only. Does not recompute metrics, prove preregistration/chronology, discover arbitrary splits, certify scientific adequacy, or prove no improvement remains.'}
