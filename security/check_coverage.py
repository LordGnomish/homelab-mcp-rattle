"""Validate source-only evidence; never infer dependency identity from a flat SBOM count."""
from __future__ import annotations
import argparse
import json
from pathlib import Path, PurePosixPath

def require(ok, message):
    if not ok:
        raise ValueError(message)

def load(path):
    def pairs(xs):
        result={}
        for k,v in xs:
            require(k not in result, 'duplicate JSON key')
            result[k]=v
        return result
    return json.loads(Path(path).read_text(encoding='utf-8'),object_pairs_hook=pairs)

def source_sca(inventory,sbom):
    require(inventory.get('schema')==2,'unknown source inventory schema')
    manifests=inventory['manifest_sha256']
    ecosystems=inventory['manifest_ecosystems']
    require(isinstance(manifests,dict) and isinstance(ecosystems,dict),'invalid manifest inventory')
    flattened=[]
    for ecosystem, paths in ecosystems.items():
        require(isinstance(ecosystem,str) and ecosystem and isinstance(paths,list) and bool(paths) and all(isinstance(p,str) for p in paths),'invalid ecosystem inventory')
        flattened.extend(paths)
    require(len(flattened)==len(set(flattened)) and set(flattened)==set(manifests),'missing/overlapping manifest ecosystem paths')
    require(sbom.get('bomFormat')=='CycloneDX' and isinstance(sbom.get('specVersion'),str) and bool(sbom['specVersion']),'invalid CycloneDX evidence')
    components=sbom.get('components',[])
    require(isinstance(components,list),'invalid components')
    types={}
    for c in components:
        require(isinstance(c,dict) and isinstance(c.get('type'),str) and isinstance(c.get('name'),str) and bool(c['name']),'invalid component')
        types[c['type']]=types.get(c['type'],0)+1
    # A Syft component can come from an unrelated ecosystem or transitive location.
    # No per-manifest identity adapter has been implemented in this docs baseline.
    scope={k:{'tracked_manifests':sorted(v),'coverage':'not_verified','identity_comparison':'not_implemented'} for k,v in sorted(ecosystems.items())}
    return {'component_count':len(components),'component_types':types,'manifest_coverage':scope,
            'sca_status':'hold_unverified_manifest_coverage' if manifests else ('scan_required' if components else 'not_applicable_no_inventoried_components'),
            'native_manifest_coverage_proven':False,'runtime_coverage':False}

def source_sast(inventory, scan):
    require(inventory.get('schema')==2,'unknown source inventory schema')
    targets=inventory['python_sast_targets']
    unsupported=inventory['unsupported_code_paths']
    require(isinstance(targets,list) and len(targets)==len(set(targets)) and all(isinstance(x,str) and x.endswith('.py') for x in targets),'invalid Python target inventory')
    require(isinstance(unsupported,list) and all(isinstance(x,str) for x in unsupported),'invalid unsupported source inventory')
    if not targets:
        require(scan is None,'unexpected SAST output for zero Python targets')
        return {'python_sast':'not_applicable_no_python_targets','python_targets':0,'unsupported_code_paths':unsupported,'native_sast':'not_verified','scope':'two local Python rules only'}
    require(isinstance(scan,dict) and scan.get('version')=='1.190.0' and scan.get('errors')==[] and scan.get('results')==[],'missing scanner output or scanner errors/findings')
    paths=scan.get('paths')
    require(isinstance(paths,dict) and isinstance(paths.get('scanned'),list),'missing scanned path evidence')
    normalized=[]
    for raw in paths['scanned']:
        require(isinstance(raw,str),'invalid scanned path')
        if raw.startswith('/src/'):
            raw=raw[len('/src/'):]
        elif raw.startswith('./'):
            raw=raw[2:]
        p=PurePosixPath(raw)
        require(not p.is_absolute() and '..' not in p.parts and raw==p.as_posix(),'invalid scanned path')
        normalized.append(raw)
    require(len(normalized)==len(set(normalized)) and set(normalized)==set(targets),'Python scan scope differs from tracked inventory')
    return {'python_sast':'executed_no_findings_in_two_rules','python_targets':len(targets),'unsupported_code_paths':unsupported,'native_sast':'not_verified','scope':'two local Python rules only'}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=('sca','sast'))
    parser.add_argument('inventory',type=Path)
    parser.add_argument('evidence')
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    inventory=load(args.inventory)
    evidence=None if args.evidence=='-' else load(args.evidence)
    result=source_sca(inventory,evidence) if args.mode=='sca' else source_sast(inventory,evidence)
    args.output.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    print(json.dumps(result,sort_keys=True))
    return 0
if __name__=='__main__':
    raise SystemExit(main())
