"""Validate source-only evidence; never infer dependency identity from a flat SBOM count."""
from __future__ import annotations
import argparse
import json
import hashlib
import re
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

def normalized_path(raw):
    require(isinstance(raw,str),'invalid evidence path')
    if raw.startswith('/src/'):
        raw=raw[len('/src/'):]
    elif raw.startswith('./'):
        raw=raw[2:]
    p=PurePosixPath(raw)
    require(raw and raw!='.' and not p.is_absolute() and '..' not in p.parts and raw==p.as_posix() and '\\' not in raw and not any(ord(ch)<32 for ch in raw),'invalid evidence path')
    return raw

def path_set(values, message):
    require(isinstance(values,list) and all(isinstance(x,str) and normalized_path(x)==x for x in values),message)
    require(len(values)==len(set(values)),message)
    return set(values)

def source_sca(inventory,sbom):
    require(isinstance(inventory,dict) and type(inventory.get('schema')) is int and inventory.get('schema')==2,'unknown source inventory schema')
    manifests=inventory['manifest_sha256']
    ecosystems=inventory['manifest_ecosystems']
    require(isinstance(manifests,dict) and isinstance(ecosystems,dict),'invalid manifest inventory')
    flattened=[]
    for ecosystem, paths in ecosystems.items():
        require(isinstance(ecosystem,str) and ecosystem and isinstance(paths,list) and bool(paths) and all(isinstance(p,str) for p in paths),'invalid ecosystem inventory')
        flattened.extend(paths)
    require(len(flattened)==len(set(flattened)) and set(flattened)==set(manifests),'missing/overlapping manifest ecosystem paths')
    require(isinstance(sbom,dict) and sbom.get('bomFormat')=='CycloneDX' and sbom.get('specVersion') in ('1.2','1.3','1.4','1.5','1.6','1.7'),'invalid CycloneDX evidence')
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
    require(isinstance(inventory,dict) and type(inventory.get('schema')) is int and inventory.get('schema')==2,'unknown source inventory schema')
    targets=inventory['python_sast_targets']
    unsupported=inventory['unsupported_code_paths']
    target_set=path_set(targets,'invalid Python target inventory')
    unsupported_set=path_set(unsupported,'invalid unsupported source inventory')
    require(all(x.endswith('.py') for x in target_set) and not (target_set & unsupported_set),'overlapping or invalid source scope')
    if not targets:
        require(scan is None,'unexpected SAST output for zero Python targets')
        return {'python_sast':'not_applicable_no_python_targets','python_targets':0,'unsupported_code_paths':unsupported,'native_sast':'not_verified','scope':'two local Python rules only'}
    require(isinstance(scan,dict) and scan.get('version')=='1.190.0' and scan.get('errors')==[] and scan.get('results')==[],'missing scanner output or scanner errors/findings')
    paths=scan.get('paths')
    require(isinstance(paths,dict) and isinstance(paths.get('scanned'),list),'missing scanned path evidence')
    normalized=[normalized_path(raw) for raw in paths['scanned']]
    require(len(normalized)==len(set(normalized)) and set(normalized)==target_set,'Python scan scope differs from tracked inventory')
    skipped=paths.get('skipped',[])
    require(isinstance(skipped,list),'invalid skipped path evidence')
    for item in skipped:
        require(isinstance(item,dict) and isinstance(item.get('path'),str),'invalid skipped path evidence')
        require(normalized_path(item['path']) not in target_set,'a required Python target is reported skipped')
    return {'python_sast':'executed_no_findings_in_two_rules','python_targets':len(targets),'unsupported_code_paths':unsupported,'native_sast':'not_verified','scope':'two local Python rules only'}

def source_archive(inventory, root):
    require(isinstance(inventory,dict) and type(inventory.get('schema')) is int and inventory.get('schema')==2,'unknown source inventory schema')
    tracked=inventory.get('tracked_files')
    require(isinstance(tracked,dict) and tracked,'missing tracked archive inventory')
    path_set(list(tracked),'invalid tracked archive paths')
    require(all(isinstance(h,str) and re.fullmatch(r'[0-9a-f]{64}',h) for h in tracked.values()),'invalid tracked hashes')
    require(isinstance(root,Path) and root.is_dir() and not root.is_symlink(),'invalid archive root')
    found={}
    for p in root.rglob('*'):
        require(not p.is_symlink(),'archive symlink')
        if p.is_dir():continue
        require(p.is_file() and p.stat().st_size<=2_000_000,'invalid archive file')
        name=p.relative_to(root).as_posix()
        require(name in tracked,'archive contains unexpected path')
        found[name]=hashlib.sha256(p.read_bytes()).hexdigest()
    require(found==tracked,'archive path/hash scope differs from tracked inventory')
    return {'scope':'source archive exact tracked path/hash inventory','tracked_files':len(found)}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=('sca','sast','archive'))
    parser.add_argument('inventory',type=Path)
    parser.add_argument('evidence')
    parser.add_argument('output',type=Path)
    args=parser.parse_args()
    inventory=load(args.inventory)
    if args.mode=='archive':
        result=source_archive(inventory,Path(args.evidence))
    else:
        evidence=None if args.evidence=='-' else load(args.evidence)
        result=source_sca(inventory,evidence) if args.mode=='sca' else source_sast(inventory,evidence)
    args.output.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
    print(json.dumps(result,sort_keys=True))
    return 0
if __name__=='__main__':
    raise SystemExit(main())
