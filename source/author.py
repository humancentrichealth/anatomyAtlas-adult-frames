"""Wave 67 adult frame crosswalk, adapted from the Wave 62 adult and later joint golden producers.
Copyright (c) 2026 Timothy Charles Holborn
CC BY-NC-ND 4.0 https://creativecommons.org/licenses/by-nc-nd/4.0/
"""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from math import sin, cos, pi, sqrt, exp, dist, acos, degrees
from pathlib import Path
from struct import unpack_from, iter_unpack
from importlib.util import spec_from_file_location, module_from_spec
import io
import json
import os
import re
import subprocess
import sys
sys.dont_write_bytecode=True


def sha(path):
    with Path(path).open("rb") as stream:
        from hashlib import file_digest
        return file_digest(stream,"sha256").hexdigest()

def native(args, log, check=True):
    if sha(SYNTH) != SYNTH_SHA:
        raise RuntimeError("Pinned Synth executable digest changed")
    env = dict(os.environ,SYNTH_INPUT_ROOT=r"C:\github",SYNTH_OUTPUT_ROOT=str(HERE))
    result = subprocess.run([str(SYNTH),*map(str,args)],cwd=HERE,env=env,
                            capture_output=True,encoding="utf-8",timeout=2400)
    log.write_text(result.stdout+"\n"+result.stderr,encoding="utf-8")
    if check and result.returncode:
        raise RuntimeError(f"Pinned Synth failed ({result.returncode}), see {log}")
    return result

def invoke(name, operation, args):
    return f'let {name} = capability.invoke("hypermedia.{operation}", {args});'

def source(blocks, resources, inputs=()):
    files=[f'{{key:"{filename}",resource:{resource}}}' for filename,resource in resources.items()]
    files += [f'{{key:"{name}",kind:"{kind}",input:"{name}"}}' for name,kind in inputs]
    return "\n".join([*blocks,"let mut asset = {files:["+",\n".join(files)+"]};",""])

def preflight(vibe):
    denied = r'boolean_3d"\s*,\s*\{[^}]*op\s*:\s*"union"|seal_leaf_assembly_10d|compile_vertebrate_anatomy_10d|import_mesh|fovea_cutter|scale\s*:\s*\[\s*-\d'
    if re.search(denied,vibe):
        raise RuntimeError("Generated Vibe contains a forbidden operation")

def execute_vibe(folder,vibe,out,inputs=()):
    folder.mkdir(parents=True,exist_ok=True)
    preflight(vibe)
    file=folder/"source.vibe"
    if file.exists() and file.read_text(encoding="utf-8") != vibe:
        raise RuntimeError(f"Retain existing source and use a new run: {file}")
    if (folder/out).exists():
        if not (folder/"export").is_dir():
            raise RuntimeError(f"Existing native bundle lacks its export: {folder/out}")
        return
    file.write_text(vibe,encoding="utf-8")
    args=["produce","--profile","files","--quality-profile","production16","--source",file]
    for key,kind,path in inputs:
        args.extend(["--input",key,kind,path])
    native([*args,"--out",folder/out,"--export-dir",folder/"export"],folder/"produce.log")

def inspect_leaf(path):
    raw = path.read_bytes()
    if raw[:6] != b"10d\0\2\0":
        raise RuntimeError(f"Expected v2 10D: {path}")
    table, count = unpack_from("<II", raw, 56)
    sections = {}
    for row in range(table, table + count*24, 24):
        offset, length = unpack_from("<II", raw, row+4)
        sections[raw[row]] = raw[offset:offset+length]
    identity = sections[15]
    typed = {unpack_from("<H", identity, row+8)[0]
             for row in range(112, len(identity), 48)}
    mesh = sections[1]
    flags, vertices, triangles = unpack_from("<HxxII", mesh)
    end = 40 + 6*vertices
    points = list(iter_unpack("<HHH", mesh[40:end]))
    faces = [tuple(points[index] for index in tri)
             for tri in iter_unpack("<HHH" if flags & 1 else "<III", mesh[end:])]
    edges = Counter()
    directed = Counter()
    incident = defaultdict(list)
    for index, (a, b, c) in enumerate(faces):
        for vertex in (a, b, c):
            incident[vertex].append(index)
        for edge in ((a,b), (b,c), (c,a)):
            edges[tuple(sorted(edge))] += 1
            directed[edge] += 1
    pending = set(range(len(faces)))
    shells = []
    while pending:
        active = [pending.pop()]
        six_volume = 0
        size = 0
        while active:
            i = active.pop()
            a, b, c = faces[i]
            size += 1
            six_volume += (a[0]*(b[1]*c[2]-b[2]*c[1])
                           - a[1]*(b[0]*c[2]-b[2]*c[0])
                           + a[2]*(b[0]*c[1]-b[1]*c[0]))
            for point in (a, b, c):
                for neighbor in incident[point]:
                    if neighbor in pending:
                        pending.remove(neighbor)
                        active.append(neighbor)
        shells.append({"triangles": size, "signedSixVolumeQuantized": six_volume})
    return {
        "meshTriangles": triangles, "meshVertices": vertices,
        "coordinateWeldedVertices": len(set(points)), "coordinateWeldedEdges": len(edges),
        "coordinateWeldedEulerCharacteristic": len(set(points))-len(edges)+triangles,
        "hasHolo": 0x306 in typed, "hasSdfb": 0x307 in typed and 0x18 in sections,
        "hasCbld": 0x305 in typed, "hasSkl2": 0x10 in sections, "hasAref": 0x301 in typed,
        "boundaryEdges": sum(n == 1 for n in edges.values()),
        "nonmanifoldEdges": sum(n > 2 for n in edges.values()),
        "unbalancedEdges": sum(directed[a,b] != directed[b,a] for a,b in edges),
        "degenerateFaces": sum(len(set(face)) < 3 for face in faces),
        "shells": sorted(shells, key=lambda shell: abs(shell["signedSixVolumeQuantized"]), reverse=True),
    }

def save(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps({**RIGHTS,**data},indent=2)+"\n",encoding="utf-8")

def sha_mesh(path):
    raw=path.read_bytes()
    table,count=unpack_from("<II",raw,56)
    for row in range(table,table+count*24,24):
        if raw[row]==1:
            offset,length=unpack_from("<II",raw,row+4)
            return sha256(raw[offset:offset+length]).hexdigest()
    raise RuntimeError(f"No inline mesh in {path}")

def decode_geometry(path):
    raw=path.read_bytes()
    table,count=unpack_from("<II",raw,56)
    entry=next(row for row in range(table,table+count*24,24) if raw[row]==1)
    offset,length=unpack_from("<II",raw,entry+4)
    mesh=raw[offset:offset+length]
    flags,_,nv,nt,*bounds=unpack_from("<HHII6f",mesh)
    end=40+nv*6
    coords=[tuple(lo+(hi-lo)*k/65535 for lo,hi,k in zip(bounds[:3],bounds[3:],vertex))
            for vertex in iter_unpack("<HHH",mesh[40:end])]
    faces=list(iter_unpack("<HHH" if flags&1 else "<III",mesh[end:]))
    if len(faces)!=nt:
        raise RuntimeError(f"Unexpected section mesh layout for {path}")
    return coords,faces

def section_contours(mesh, plane):
    points, faces = mesh
    distances=[sum(a*b for a,b in zip(p,plane))+plane[3] for p in points]
    pivot=max(range(3),key=lambda i:abs(plane[i]))
    u,v=[i for i in range(3) if i != pivot]
    links=defaultdict(set)
    for a,b,c in faces:
        cross=[]
        for i,j in ((a,b),(b,c),(c,a)):
            di,dj=distances[i],distances[j]
            if (di < 0)==(dj < 0):
                continue
            t=di/(di-dj)
            cross.append(tuple(round(points[i][k]+t*(points[j][k]-points[i][k]),8) for k in (u,v)))
        if len(cross)==2 and cross[0] != cross[1]:
            a,b=cross
            links[a].add(b)
            links[b].add(a)
    if any(len(adj)!=2 for adj in links.values()):
        raise ValueError("Non-closed section intersection")
    unseen=set(links)
    rings=[]
    while unseen:
        first=unseen.pop()
        ring=[first]
        prev,current=first,min(links[first])
        while current != first:
            unseen.remove(current)
            ring.append(current)
            prev,current=current,next(p for p in links[current] if p!=prev)
        rings.append(ring)
    def inside(point, ring):
        x,y=point
        return sum((a[1]>y)!=(b[1]>y) and x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]
                   for a,b in zip(ring,ring[1:]+ring[:1]))%2
    results=[]
    for ring in rings:
        nested=sum(inside(ring[0],other) for other in rings if other is not ring)%2==1
        area=abs(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(ring,ring[1:]+ring[:1])))/(2*abs(plane[pivot]))
        mins=[min(p[k] for p in ring) for k in range(2)]
        maxs=[max(p[k] for p in ring) for k in range(2)]
        results.append(dict(enclosedPositiveContour=nested,areaM2=area,
                            axes=[u,v],boundsM=[mins,maxs],vertices=len(ring)))
    return sorted(results,key=lambda row:-row["areaM2"])

def pin(path):
    return {"path":path.resolve().as_posix(),"sha256":sha(path),"bytes":path.stat().st_size}

def write_doc(run, name, content):
    path=run/name
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(content,encoding="utf-8")

def reopen_overlay(run):
    strict=run/"strict"
    strict.mkdir(exist_ok=True)
    main=run/f"{SLUG}.hmc"
    replay=strict/main.name
    if not replay.exists():
        native(["produce","--reopen",main,"--out",replay,"--export-dir",strict/"export"],run/"reopen.log")
    if sha(replay)!=sha(main):
        raise RuntimeError("Strict reopen is not byte-equal")
    return replay

def preview_overlay(run):
    primary=run/"export"/f"{SLUG}.10d"
    names=("front-view-assumed.png","side-view-assumed.png","three-quarter-view-assumed.png")
    if all((run/"preview"/name).exists() for name in names):
        return
    native(["preview","--asset",primary,"--out",run/"preview","--hmc",run/f"{SLUG}.hmc",
            "--asset-key",f"outputs/{SLUG}.10d"],run/"preview.log")

def verify_overlay(run):
    result=native(["verify-outputs",run/"export"],run/"verify.log")
    report=json.loads(result.stdout)
    if report["overall_technical_status"]!="pass":
        raise RuntimeError(f"Native output verification failed: {run/'verify.log'}")
    return report

def read_cbor(stream):
    # QBDL v1 writes a definite-length CBOR footer.
    def take(count):
        data = stream.read(count)
        if len(data) != count:
            raise ValueError("Truncated CBOR footer")
        return data

    header = take(1)[0]
    kind, extra = divmod(header, 32)
    if extra >= 28:
        raise ValueError("Unsupported CBOR header")
    value = extra if extra < 24 else int.from_bytes(take(1 << (extra - 24)), "big")
    if kind == 0:
        return value
    if kind == 1:
        return -1 - value
    if kind == 2:
        return take(value)
    if kind == 3:
        return take(value).decode("utf-8")
    if kind == 4:
        return [read_cbor(stream) for _ in range(value)]
    if kind == 5:
        return {read_cbor(stream): read_cbor(stream) for _ in range(value)}
    if kind == 7 and extra in (20, 21, 22):
        return {20: False, 21: True, 22: None}[extra]
    raise ValueError("Unsupported CBOR type in package index")

def verify_hmc_members(bundle, export, names):
    """Verify native bundle contents against their indexed and exported bytes."""
    verified = {}
    with bundle.open("rb") as stream:
        header = stream.read(64)
        version, flags, count, start, size, total = unpack_from("<HHIQQQ", header, 4)
        if header[:4] != b"QBDL" or version != 1 or total != bundle.stat().st_size or start+size != total:
            raise RuntimeError(f"Invalid QBDL bundle structure: {bundle}")
        stream.seek(start)
        index = io.BytesIO(stream.read(size))
        rows = read_cbor(index)
        entries = {row["key"]:row for row in rows}
        if count != len(entries) or index.tell() != size:
            raise RuntimeError(f"Invalid QBDL member index: {bundle}")
        for name in names:
            key = "outputs/" + name
            row = entries[key]
            offset,length = row["offset"],row["length"]
            if offset < 64 or offset%(4096 if flags & 1 else 64) or offset+length > start:
                raise RuntimeError(f"Invalid QBDL member extent: {key}")
            stream.seek(offset)
            data = stream.read(length)
            digest = sha256(data).hexdigest()
            if digest != bytes(row["sha256"]).hex() or digest != sha(export/name):
                raise RuntimeError(f"QBDL member digest mismatch: {key}")
            verified[key] = digest
    return verified

def vibe_data(obj):
    return re.sub(r'"([A-Za-z_][A-Za-z_0-9]*)":', r'\1:', json.dumps(obj,separators=(",",":")))

def sq(value):
    return json.dumps(value,ensure_ascii=False)

def claim(iri, predicate, obj):
    return f"<{iri}> {predicate} {obj} .\n"

def q_hash(iri):
    value=0xcbf29ce484222325
    for char in iri.encode("utf-8"):
        value=((value^char)*0x100000001b3)&0xffffffffffffffff
    return value&0x0fffffffffffffff

def validate_overlay(run):
    vertices,_=decode_geometry(run/"export"/(SLUG+".10d"))
    span=max(p[1] for p in vertices)-min(p[1] for p in vertices)
    model = {
        "height_or_length_m":(span,"Derived"),
        "body_mass_kg":("Unknown","Unknown"),
        "cortical_bmd_g_cm3":("Unknown","Unknown"),
        "kinematic_solver_regime":("Teaching ArticulatedRigidBodyDca descriptor","ModelAssumption"),
        "joint_swing_twist_limits":([.25,.17,-.16,.16],"ModelAssumption"),
        "musculotendon_actuation_pathways":("Unknown","Unknown"),
        "multiscale_strata_l0_l6":(["L0","L1","L2","L3","L4","L5","L6QuantumPhysics"],"Derived"),
    }
    payload={"subject_class":"HumanAnatomy","asset_10d_path":str(run/"export"/(SLUG+".10d")),
             "fields":[dict(name=key,value=val,claim_basis=basis) for key,(val,basis) in model.items()],
             "data_ttl":(run/"element.n3").read_text(encoding="utf-8"),
             "shapes_ttl":(run/"element.shacl.ttl").read_text(encoding="utf-8")}
    requests=[
        {"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-03-26","capabilities":{},
           "clientInfo":{"name":PRODUCER,"version":"1"}}},
        {"jsonrpc":"2.0","method":"notifications/initialized"},
        {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"synth_validate_model","arguments":payload}},
    ]
    env=dict(os.environ,SYNTH_INPUT_ROOT=r"C:\github",SYNTH_OUTPUT_ROOT=str(HERE))
    if sha(SYNTH)!=SYNTH_SHA:
        raise RuntimeError("Pinned Synth executable digest changed")
    result=subprocess.run([str(SYNTH),"mcp"],cwd=HERE,env=env,
                          input="\n".join(map(json.dumps,requests))+"\n",
                          capture_output=True,encoding="utf-8",timeout=180)
    (run/"validate.log").write_text(result.stdout+"\n"+result.stderr,encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"Native model validation failed: {run/'validate.log'}")
    messages=[json.loads(line) for line in result.stdout.splitlines() if line.startswith("{")]
    response=next(message for message in messages if message.get("id")==2)
    report=response["result"].get("structuredContent") or json.loads(response["result"]["content"][0]["text"])
    save(run/"validation-receipt.json",report)
    if report.get("status")!="pass" or '"conforms": true' not in json.dumps(report):
        raise RuntimeError(f"Model validation status/conformance failed: {run/'validation-receipt.json'}")
    return report

def vec_sub(a, b):
    return tuple(x-y for x,y in zip(a,b))

def vec_dot(a, b):
    return sum(x*y for x,y in zip(a,b))

def surface_footprint(mesh, query):
    points,faces=mesh
    best_distance=1.
    for idx,(a,b,c) in enumerate(faces):
        p,q,r=points[a],points[b],points[c]
        va,vb=vec_sub(q,p),vec_sub(r,p)
        qp=vec_sub(query,p)
        d00,d01,d11,d20,d21=vec_dot(va,va),vec_dot(va,vb),vec_dot(vb,vb),vec_dot(qp,va),vec_dot(qp,vb)
        div=d00*d11-d01*d01
        options=[]
        if abs(div)>1.e-22:
            v=(d11*d20-d01*d21)/div
            w=(d00*d21-d01*d20)/div
            if min(v,w,1-v-w)>=0.0:
                options.append((1-v-w,v,w))
        triangle=(p,q,r)
        for i,j in ((0,1),(1,2),(2,0)):
            edge=vec_sub(triangle[j],triangle[i])
            extent=vec_dot(edge,edge)
            t=max(0.,min(1.,vec_dot(vec_sub(query,triangle[i]),edge)/extent)) if extent else 0.
            weights=[0.,0.,0.]
            weights[i],weights[j]=1.-t,t
            options.append(weights)
        for weights in options:
            point=tuple(sum(w*u[k] for w,u in zip(weights,triangle)) for k in range(3))
            distance=dist(query,point)
            if distance<best_distance:
                best_distance=distance
                best=([round(n,9) for n in point],idx,list(weights))
    return best

def cross_vec(a,b):
    return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])

def decode_field(field):
    from itertools import product
    from functools import lru_cache
    raw=field.read_bytes()
    version,encoding,count=unpack_from("<HBxI",raw,4)
    if raw[:4]!=b"SDFB" or version not in (2,3) or encoding!=1:
        raise ValueError("Unrecognized native sparse signed field")
    origin=unpack_from("<3f",raw,12)
    basis=unpack_from("<3f",raw,24)
    scale=unpack_from("<f",raw,36)[0]
    stride=(len(raw)-64)//count
    bricks={}
    for byte in range(64,len(raw),stride):
        x,y,z,level=unpack_from("<IIIB",raw,byte)
        bricks[(level,x,y,z)]=byte+64
    top=max(row[0] for row in bricks)
    shape=tuple((n*8-1)*2**top+1 for n in unpack_from("<3I",raw,40))
    spacing=tuple(d/2**top for d in basis)
    @lru_cache(maxsize=180000)
    def sdf(index,level=top):
        x,y,z=index
        key=(level,x//8,y//8,z//8)
        if key in bricks:
            return unpack_from("<h",raw,bricks[key]+2*(x%8+8*(y%8)+64*(z%8)))[0]*scale
        if level==0:
            return 32767*scale
        axes=[[(v//2,1.)] if not v%2 else [(v//2,.5),(v//2+1,.5)] for v in index]
        return sum(wx*wy*wz*sdf((i,j,k),level-1) for (i,wx),(j,wy),(k,wz) in product(*axes))
    def metres(p):
        return tuple(o+i*d for i,o,d in zip(p,origin,spacing))
    def index(p):
        return tuple(max(0,min(n-1,round((w-o)/d))) for w,o,d,n in zip(p,origin,spacing,shape))
    return shape, spacing, sdf, metres, index

def flood_14(start, shape, signed, metres, permitted=lambda p:True, target=None):
    from collections import deque
    from itertools import product
    if signed(start)<=0:
        raise RuntimeError(f"Signed flood seed is not positive: {metres(start)}")
    axial=[tuple(sign*j for j in edge) for edge in product((0,1),repeat=3) if any(edge) for sign in (-1,1)]
    queued=deque((start,)); prev={start:None}
    boundary=False
    while queued:
        point=queued.popleft()
        boundary|=any(i in (0,n-1) for i,n in zip(point,shape))
        if point==target:
            path=[point]
            while prev[path[-1]] is not None:
                path.append(prev[path[-1]])
            return dict(reachedTarget=True,visited=len(prev),pathM=[metres(p) for p in path[::-1]])
        for edge in axial:
            candidate=tuple(i+d for i,d in zip(point,edge))
            if (candidate not in prev and all(0<=i<n for i,n in zip(candidate,shape))
                    and permitted(metres(candidate)) and signed(candidate)>0):
                prev[candidate]=point
                queued.append(candidate)
    pts=[metres(p) for p in prev]
    extrema=[tuple(f(p[c] for p in pts) for c in range(3)) for f in (min,max)]
    return dict(reachedTarget=False,visited=len(prev),boundaryEscape=boundary,boundsM=extrema)

HERE=Path(__file__).resolve().parent
SYNTH=Path("C:/github/synth/target-prod/debug/synth.exe")
SYNTH_SHA="8f482ddbda9bf10644d927b88e6f6a25159f6f4ace2f8bcd087a06382a177e04"
PRODUCER="w67-p7-adult-frames-crosswalk"
JOB="ADULT-FRAMES"
ASSET="urn:qualia:anatomy:medical-atlas:body:adult-reference:adult-female-and-male-registered-whole-body-skeletal-visceral-coordinate-crosswalk-envelope-skl2:r2"
SLUG=ASSET.split(":")[-2]
NS="https://schema.qualiadb.org/medical-atlas#"
COPYRIGHT="Copyright (c) 2026 Timothy Charles Holborn"
LICENSE="CC BY-NC-ND 4.0"
LICENSE_URI="https://creativecommons.org/licenses/by-nc-nd/4.0/"
RIGHTS=dict(copyright=COPYRIGHT,license=LICENSE,licenseIri=LICENSE_URI)
HEADER=[f"// {COPYRIGHT}\n// {LICENSE} {LICENSE_URI}",'requires [capability("capability.invoke")];']
WALL=ASSET+"#registered-somatic-tissue"
CAVITIES={
    "neural":"registered-axial-cranial-spinal-conduit-lumen",
    "visceral":"registered-thoracoabdominopelvic-visceral-cavity",
}
SCOPES={"neural":"neural","thoracic":"visceral","peritoneal":"visceral"}
ORIGINAL=HERE.parents[1]/"anatomy-wave62"
SEXES=("male","female")
SOURCE_IDS={s:f"urn:qualia:anatomy:medical-atlas:body:adult-reference:adult-{s}-registered-axial-pelvic-thoracic-and-limb-reference-envelope:r1" for s in SEXES}
SLUGS={s:i.split(":")[-2] for s,i in SOURCE_IDS.items()}
PRIOR_ROOTS={sex:ORIGINAL/f"adult-{sex}-frame-r1" for sex in SEXES}
PRIOR={sex:root/"canonical" for sex,root in PRIOR_ROOTS.items()}
REVIEWED_PACKAGE=Path("C:/github/anatomy/working/medical-atlas/production-wave-62/evidence/packages")
PRIOR_PINS={
    "male":("723ff8d8592a49bd9cc7dab97e3fa0ead997d551cbd7b306be361d582857713f","4bebf0ebbc370497c15bea9441f12664299aaad26b1589d5937cdd49652a2d93"),
    "female":("e01d120434e01815de6e2e3ca5f83b32e114c349d764e4c3b18f183378b2f738","238b0f6698d13aad236d260f7fe07cf4093e72a9f843bd97c18227560ddf10ff"),
}
ONTOLOGY=Path("C:/github/ontology/biomedical")
FMA="http://purl.org/sig/ont/fma/fma"
UBERON="http://purl.obolibrary.org/obo/UBERON_"
LABELS={"cranial-cavity":(FMA+"9644","cranial"),"vertebral-canal":(FMA+"9680","vertebral"),
        "thoracic-cavity":(FMA+"7565","thoracic"),"peritoneal-cavity":(FMA+"14704","peritoneal"),
        "vertebral-canal-uberon":(UBERON+"0006692","vertebral"),
        "cranial-cavity-uberon":(UBERON+"0013411","cranial"),
        "thoracic-cavity-uberon":(UBERON+"0002224","thoracic")}
FEMALE_LIMBS=("left-upper-limb","right-upper-limb","left-lower-limb","right-lower-limb")
SECTIONS={
    "midsagittal-whole-body-datum-oblique-cranial":("neural",(0.9015230574682737,0.4327310675847713,0.,-.7088134887038554),
        "Oblique companion through the registered cranial neural conduit"),
    "coronal-acromial-acetabular-crosswalk-oblique-thoracic":("thoracic",(6/sqrt(118),1/sqrt(118),9/sqrt(118),-.21273),
        "Oblique thoracic companion to acromial–acetabular coronal datum"),
    "axial-thoracic-pelvic-registration":("peritoneal",(0.,1.,0.,-.985),
        "Axial abdominopelvic registration at the 985 mm male datum"),
}
CONTROLS={
    "midsagittal-whole-body-datum":("neural",(1.,0.,0.,0.),"Exact median sagittal source control"),
    "coronal-acromial-acetabular-crosswalk":("thoracic",(0.,0.,1.,.016),"Coronal acromial–acetabular teaching datum"),
}


def cavity(scope):
    return ASSET+"#"+CAVITIES[SCOPES.get(scope,scope)]


def male_geometry():
    path=PRIOR["male"]/"native-construction.vibe"
    rows=[ln for ln in path.read_text(encoding="utf-8-sig").splitlines()
          if not ln.startswith(("let sealed_neural", "let rigged", "let mut asset", "{key:"))]
    if "let wall_mesh = " not in "\n".join(rows):
        raise RuntimeError("Pinned male native construction missing wall")
    return rows


def input_original(sex,suffix):
    path=REVIEWED_PACKAGE/(SLUGS[sex]+"-r1")/(SLUGS[sex]+suffix)
    if suffix in (".10d",".hmc"):
        digest=PRIOR_PINS[sex][0 if suffix==".10d" else 1]
        if sha(path)!=digest:
            raise RuntimeError(f"Reviewed source changed: {path}")
    return path


def original_authors():
    result={}
    for sex in SEXES:
        spec=spec_from_file_location("frame62_"+sex,PRIOR_ROOTS[sex]/"author.py")
        mod=module_from_spec(spec)
        spec.loader.exec_module(mod)
        result[sex]=mod
    return result


def native_landmarks():
    prior=original_authors()
    male={n:tuple(p) for n,_,p in prior["male"].AXIAL}
    male.update({n:tuple(p) for n,p in prior["male"].BODY_LANDMARKS})
    female={n:tuple(p) for n,_,p in prior["female"].ANCHORS}
    pairs={
        "pelvic-origin":("pelvic-girdle","pelvis"),
        "lumbar-axis":("lumbar-axis","lumbar-spine"),
        "thoracic-axis":("thoracic-axis","thoracic-spine"),
        "cervical-axis":("cervical-axis","cervical-spine"),
        "pubic-symphysis":("anterior-superior-symphysis","pubic-symphysis"),
        "sacral-promontory":("sacral-promontory","sacral-promontory"),
    }
    for side in ("left","right"):
        for semantic,m,f in (("acromion","scapular-girdle","acromion"),("humeral-head","humeral-head","shoulder"),
                             ("elbow","elbow","elbow"),("wrist","wrist","wrist"),("acetabulum","acetabulum","hip"),
                             ("knee","knee","knee"),("ankle","ankle","ankle"),("foot","foot","foot")):
            pairs[f"{side}-{semantic}"]=(f"{side}-{m}",f"{side}-{f}")
    return male,female,pairs


def rig_entries():
    source_male,source_female,pairs=native_landmarks()
    rows=[dict(iri=ASSET,swing_twist_rad=[0,0,0,0],confidence_q8=122)]
    slots={ASSET:0}
    terms={}
    def add(name,parent,point=None,source_name=None):
        slot=len(rows)
        slots[name]=slot
        rows.append(dict(iri=name,parent=slots[parent],swing_twist_rad=[0.02,0.02,-0.02,0.02],
                 observation_method=0,epistemic_tier=6,confidence_q8=122))
        if point is not None:
            terms[name]=dict(slot=slot,point=point,parent=parent,sourceName=source_name)
    for sex,points in (("male",source_male),("female",source_female)):
        root=ASSET+"#"+sex+"-frame"
        add(root,ASSET)
        for concept,(m,f) in pairs.items():
            anatomical_source=m if sex=="male" else f
            parent=root
            # Mechanical path remains anatomically ordered for both source trees.
            child=concept.split("-",1)[-1]
            side=concept.split("-",1)[0]
            ancestor={"humeral-head":"acromion","elbow":"humeral-head","wrist":"elbow",
                      "knee":"acetabulum","ankle":"knee","foot":"ankle"}.get(child)
            if ancestor:
                parent=ASSET+"#"+sex+"-"+side+"-"+ancestor
            add(ASSET+"#"+sex+"-"+concept,parent,points[anatomical_source],anatomical_source)
    add(cavity("neural"),ASSET+"#male-cervical-axis")
    add(cavity("visceral"),ASSET+"#male-pelvic-origin")
    return rows,terms


def male_stage(attempt,scope):
    run=attempt/("seal-"+scope)
    rows=male_geometry()
    budget=56 if scope=="neural" else 48
    region={"thoracic":[[.026,1.188,.006],[.153,1.397,.105]],
            "peritoneal":[[-.110,.919,-.082],[.110,1.028,.095]]}.get(scope)
    suffix=",refinement_bounds:"+json.dumps(region) if region else ""
    rows.append(invoke("sealed","manifold.seal_sdf_brick_10d",
                 f'{{mesh:wall_mesh,entity_iri:"{ASSET}",wall_iri:"{WALL}",lumen_iri:"{cavity(scope)}",'
                 f'resolution:{budget},padding:0.004,narrow_band_voxels:4.0{suffix}}}'))
    outputs={scope+"-section-source.10d":"sealed.asset",scope+".sdfb":"sealed.field"}
    if scope=="neural":
        joints,_=rig_entries()
        rows.append(invoke("crosswalk","kinetics.compile_skl2_rig","{source:sealed.asset,joints:"+vibe_data(joints)+"}"))
        outputs[SLUG+".10d"]="crosswalk.container_10d"
        outputs[SLUG+".sdfb"]="sealed.field"
    execute_vibe(run,source(rows,outputs),SLUG+".hmc")


def female_rig_stage(attempt):
    original=PRIOR["female"]/"native-seals-base-lattice"/"neural"/"source.vibe"
    rows=[]
    for line in original.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("let rigged"):
            break
        rows.append(line)
    joints,_=rig_entries()
    rows.append(invoke("crosswalk","kinetics.compile_skl2_rig","{source:sealed.asset,joints:"+vibe_data(joints)+"}"))
    execute_vibe(attempt/"female-native-seal",source(rows,{"female-native-crosswalk.10d":"crosswalk.container_10d",
        "female-native-whole-trunk-field.sdfb":"sealed.field","female-native-pre-rig.10d":"sealed.asset"}),SLUG+".hmc")

def male_source(attempt,scope):
    return attempt/("seal-"+scope)/"export"/(scope+"-section-source.10d")


def cut_stage(attempt):
    rows=HEADER.copy()
    resources={}
    inputs=[]
    for name,(scope,plane,_) in {**SECTIONS,**CONTROLS}.items():
        p=male_source(attempt,scope)
        alias=scope+".10d"
        if not any(k==alias for k,*_ in inputs):
            inputs.append((alias,"10d",p))
        var=name.replace("-","_")
        rows.append(invoke(var,"manifold.configure_interactive_cutaway",
                           '{source:'+sq(alias)+',plane_abcd:'+json.dumps(plane)+'}'))
        key=("diagnostics/exact/" if name in CONTROLS else "sections/")+name+".json"
        resources[key]=var+".descriptor"
    execute_vibe(attempt/"native-cuts",source(rows,resources),SLUG+".hmc",inputs)


def frame_receipt(attempt):
    male,female,pairs=native_landmarks()
    male_leaf=input_original("male",".10d")
    female_leaf=input_original("female",".10d")
    paths={"male-primary":male_leaf,"female-trunk":female_leaf}
    paths.update({key:PRIOR["female"]/"export"/"registration"/(key+".10d") for key in FEMALE_LIMBS})
    meshes={k:decode_geometry(p) for k,p in paths.items()}
    roots={sex:points for sex,points in (("male",male),("female",female))}
    difference=tuple(female["pelvis"][i]-male["pelvic-girdle"][i] for i in range(3))
    marks={}
    for concept,(m,f) in pairs.items():
        records={}
        for sex,source in (("male",m),("female",f)):
            point=roots[sex][source]
            key=sex+("-primary" if sex=="male" else "-trunk")
            if sex=="female" and "-" in concept:
                side,sub=concept.split("-",1)
                if side in ("left","right") and sub in {"acromion","humeral-head","elbow","wrist","acetabulum","knee","ankle","foot"}:
                    key=side+("-upper-limb" if sub in {"acromion","humeral-head","elbow","wrist"} else "-lower-limb")
            fit,triangle,barycentric=surface_footprint(meshes[key],point)
            records[sex]=dict(originalDatum=source, preservedPointM=point, nativeState=pin(paths[key]),frameKey=key,
                nearestSurfacePointM=fit,nearestSurfaceTriangle=triangle,triangleBarycentric=barycentric,
                distanceToNearestSurfaceM=dist(point,fit),
                sourceDatumIri=SOURCE_IDS[sex]+"#"+source)
        male_p=male[m]
        female_p=female[f]
        transferred=tuple(male_p[i]+difference[i] for i in range(3))
        inverse=tuple(transferred[i]-difference[i] for i in range(3))
        delta=tuple(female_p[i]-male_p[i] for i in range(3))
        reconstructed=tuple(male_p[i]+delta[i] for i in range(3))
        reverted=tuple(reconstructed[i]-delta[i] for i in range(3))
        marks[concept]=dict(**records,pelvicCentredPredictedFemaleM=transferred,
                            pelvicCentredResidualM=dist(transferred,female_p),rigidInverseErrorM=dist(inverse,male_p),
                            pairSpecificDisplacementM=delta,pairSpecificForwardErrorM=dist(reconstructed,female_p),
                            pairSpecificInverseErrorM=dist(reverted,male_p))
    norms=[p["pelvicCentredResidualM"] for p in marks.values()]
    euclid=max(p["rigidInverseErrorM"] for p in marks.values())
    result=dict(sourceFrames={sex:dict(member=pin(input_original(sex,".10d")),bundle=pin(input_original(sex,".hmc")))
                              for sex in SEXES},
         frameAxes="X patient-left, Y superior, Z anterior, metres. Both frames upright; no scale, reflection or datum renormalization.",
         pelvicCentredRigidTranslation=dict(rotation=[[1,0,0],[0,1,0],[0,0,1]],translationM=difference,
                 roundTripErrorMaxM=euclid,FemaleTargetResidualRMSM=sqrt(sum(n*n for n in norms)/len(norms)),
                 FemaleTargetResidualMaxM=max(norms)),
         anatomicalMatch="Source-specific anatomical datum substitution, not a whole-body deformation. Pair-specific deltas are only valid at named landmarks. Closest native faces are geometry references to the available envelope, not verified internal osteological surface measurements.",
         landmarks=marks)
    save(attempt/"source-frame-registration.json",result)
    return result


def component_report(attempt):
    case={"neural":(0.,1.625,-.012),"thoracic":(.02,1.265,.018),"peritoneal":(.001,1.010,.01)}
    rows={}
    for scope,seed in case.items():
        path=attempt/("seal-"+scope)/"export"/(scope+".sdfb")
        shape,spacing,sdf,metres,index=decode_field(path)
        # Use a nearby exactly positive index rather than an exterior proxy.
        start=index(seed)
        result=flood_14(start,shape,sdf,metres)
        if result["boundaryEscape"]:
            raise RuntimeError(f"{scope} leaks to exterior")
        rows[scope]=dict(field=pin(path),source=pin(male_source(attempt,scope)),dims=shape,spacingM=spacing,seedM=metres(start),result=result)
    save(attempt/"native-cavity-connectivity.json",rows)
    return rows


def field_preview(attempt):
    display=PRIOR["female"]/"export"/"registration"/"bilateral-limb-registration-display.10d"
    out=attempt/"female-native-registered-preview"
    if not out.exists():
        native(["preview","--asset",display,"--out",out],attempt/"female-native-registered-preview.log")




N3_NOTICE=f"# {COPYRIGHT}\n# {LICENSE} {LICENSE_URI}\n"
PREFIX="""@prefix a: <https://schema.qualiadb.org/medical-atlas#> .
@prefix dct: <http://purl.org/dc/terms/> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
"""
LINKS={"midsagittal-whole-body-datum":"midsagittal-whole-body-datum-oblique-cranial",
       "coronal-acromial-acetabular-crosswalk":"coronal-acromial-acetabular-crosswalk-oblique-thoracic"}


def confirm_identity(run):
    report={}
    for name,(iri,fragment) in LABELS.items():
        vault=ONTOLOGY/("FMA/fma.q42" if iri.startswith(FMA) else "uberon/uberon.q42")
        q=f"SELECT ?label WHERE {{ <{iri}> <http://www.w3.org/2000/01/rdf-schema#label> ?label }}"
        result=native(["sparql","--vault",vault,"--query",q,"--format","json","--limit",8],
                      run/("ontology-"+name+".log"))
        labels=[row["?label"] for row in json.loads(result.stdout)["bindings"]]
        if not any(fragment in label.lower() for label in labels):
            raise RuntimeError(f"Ontology verification failed for {name}: {labels}")
        report[name]=dict(iri=iri,labels=labels,vault=pin(vault))
    save(run/"ontology-labels.json",report)
    return report


def prepare_overlay(run,attempt,alignment):
    labels=confirm_identity(run)
    _,joints=rig_entries()
    _,_,pairs=native_landmarks()
    doc=[N3_NOTICE,PREFIX,claim(ASSET,"a","a:HumanAnatomy"),
         claim(ASSET,"dct:creator",sq("Timothy Charles Holborn")),
         claim(ASSET,"dct:rights",sq(COPYRIGHT)),claim(ASSET,"dct:license",f"<{LICENSE_URI}>")]
    for sex in SEXES:
        base=ASSET+"#"+sex+"-frame"
        archive=alignment["sourceFrames"][sex]
        doc+= [claim(base,"a","a:SourceFrame"),claim(ASSET,"a:comparesFrame",f"<{base}>"),
               claim(base,"dct:source",f"<{SOURCE_IDS[sex]}>"),
               claim(base,"a:sourceSHA256",sq(archive["member"]["sha256"])),
               claim(base,"a:sourceBundleSHA256",sq(archive["bundle"]["sha256"])),
               claim(base,"a:scope",sq("Integrated full-body native state" if sex=="male" else
                     "Native cavity-bearing trunk and a separately source-bound limb display")),
               claim(base,"a:crosswalkRigMember",sq("outputs/"+(SLUG+".10d" if sex=="male" else
                     "frames/female-native-crosswalk.10d")))]
    for semantic, evidence in labels.items():
        doc.append(claim(ASSET+"#"+semantic,"a:ontologyCrossReference",f"<{evidence['iri']}>"))
    for scope,label in (("neural","Registered cranial–spinal axial conduit"),
                         ("visceral","Thoracoabdominopelvic visceral registration region")):
        iri=cavity(scope)
        doc += [claim(iri,"rdfs:label",sq(label)),claim(ASSET,"a:namedCavity",f"<{iri}>"),
                claim(iri,"a:boundedBy",f"<{WALL}>")]
    for scope,label in (("thoracic","Thoracic pleuropericardial component"),
                       ("peritoneal","Abdominopelvic peritoneal component")):
        iri=ASSET+"#"+scope+"-physical-component"
        doc += [claim(iri,"rdfs:label",sq(label)),
                claim(iri,"a:partOf",f"<{cavity('visceral')}>"),
                claim(iri,"a:sourceComponent",f"<{SOURCE_IDS['male']}#"+
                      ("male-thoracic-pleuropericardial-cavity" if scope=="thoracic" else
                       "male-abdominopelvic-peritoneal-cavity")+">")]
    for name,(scope,plane,label) in {**SECTIONS,**CONTROLS}.items():
        node=ASSET+"#"+name
        doc += [claim(node,"rdfs:label",sq(label)),claim(node,"a:planeABCD",sq(str(list(plane)))),
                claim(node,"a:sourceSHA256",sq(sha(male_source(attempt,scope))))]
        if name not in CONTROLS:
            doc += [claim(node,"a","a:NamedSection"),
                    claim(node,"a:target",f"<{cavity(scope)}>"),
                    claim(node,"a:descriptorMember",sq("outputs/sections/"+name+".json"))]
        else:
            doc += [claim(node,"a:exactControlDescriptor",sq("outputs/diagnostics/exact/"+name+".json")),
                    claim(node,"a:isolatingCompanion",f"<{ASSET}#{LINKS[name]}>")]
            companion=ASSET+"#"+LINKS[name]
            alternate=SECTIONS[LINKS[name]][1]
            dot=sum(a*b for a,b in zip(plane[:3],alternate[:3]))
            doc += [claim(companion,"a:normalDifferenceDegrees",str(degrees(acos(dot)))),
                    claim(companion,"a:offsetDeltaM",str(alternate[3]-plane[3]))]
    for concept,(m,f) in pairs.items():
        pair=ASSET+"#crosswalk-"+concept
        datums=alignment["landmarks"][concept]
        doc += [claim(pair,"a","a:AtlasDatumCorrespondence"),
                claim(pair,"a:fromDatum",f"<{ASSET}#male-{concept}>"),
                claim(pair,"a:toDatum",f"<{ASSET}#female-{concept}>"),
                claim(pair,"a:pairDisplacementM",sq(str(list(datums["pairSpecificDisplacementM"])))),
                claim(pair,"a:rigidPredictionResidualM",str(datums["pelvicCentredResidualM"]))]
        for sex in SEXES:
            iri=ASSET+"#"+sex+"-"+concept
            item=joints[iri]
            witness=datums[sex]
            doc += [claim(iri,"a","a:FrameDatum"),claim(iri,"a:frame",f"<{ASSET}#{sex}-frame>"),
                    claim(iri,"a:skl2Slot",str(item["slot"])),claim(iri,"a:skl2Parent",f"<{item['parent']}>"),
                    claim(iri,"a:coordinateM",sq(str(list(item["point"])))),
                    claim(iri,"a:sourceDatum",f"<{witness['sourceDatumIri']}>"),
                    claim(iri,"a:surfaceWitnessSHA256",sq(witness["nativeState"]["sha256"])),
                    claim(iri,"a:surfaceWitnessTriangle",str(witness["nearestSurfaceTriangle"])),
                    claim(iri,"a:surfaceWitnessWeights",sq(str(list(witness["triangleBarycentric"]))))]
    write_doc(run,"element.n3","".join(doc))
    write_doc(run,"authorship.n3",N3_NOTICE+PREFIX+claim(ASSET,"dct:creator",sq("Timothy Charles Holborn"))
              +claim(ASSET,"dct:license",f"<{LICENSE_URI}>")+claim(ASSET,"dct:rights",sq(COPYRIGHT)))
    write_doc(run,"partonomy-rules.n3",N3_NOTICE+PREFIX+
              "{ ?a a:partOf ?b . ?b a:partOf ?c } => { ?a a:partOf ?c } .\n")
    write_doc(run,"element.shex",N3_NOTICE+"""PREFIX a: <https://schema.qualiadb.org/medical-atlas#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>
<Reference> { a:comparesFrame IRI {2} ; a:namedCavity IRI {2} }
<Datum> { a:frame IRI ; a:skl2Slot xsd:integer ; a:coordinateM xsd:string ; a:sourceDatum IRI }
<Section> { a:target IRI ; a:sourceSHA256 xsd:string ; a:planeABCD xsd:string }
""")
    write_doc(run,"element.shacl.ttl",N3_NOTICE+PREFIX+"""@prefix sh: <http://www.w3.org/ns/shacl#> .
a:CrosswalkShape a sh:NodeShape ; sh:targetClass a:HumanAnatomy ; sh:property a:PairOfFrames, a:NamedCavityCount .
a:PairOfFrames sh:path a:comparesFrame ; sh:minCount 2 ; sh:maxCount 2 ; sh:nodeKind sh:IRI .
a:NamedCavityCount sh:path a:namedCavity ; sh:minCount 2 ; sh:maxCount 2 ; sh:nodeKind sh:IRI .
a:DatumShape a sh:NodeShape ; sh:targetClass a:FrameDatum ; sh:property a:ParentFrame, a:Skl2Address, a:ThreeCoordinates .
a:ParentFrame sh:path a:frame ; sh:minCount 1 ; sh:maxCount 1 ; sh:nodeKind sh:IRI .
a:Skl2Address sh:path a:skl2Slot ; sh:minCount 1 ; sh:maxCount 1 ; sh:datatype xsd:integer .
a:ThreeCoordinates sh:path a:coordinateM ; sh:minCount 1 ; sh:maxCount 1 ; sh:datatype xsd:string .
""")
    lines=[N3_NOTICE.rstrip(),"schema: yaml-ld-q42/v2",f"id: {sq(ASSET)}","strata:"]
    strata={"L0":"Whole male 56³ native signed reference with true separate axial, thoracic and abdominopelvic spaces",
            "L1":"Native SKL2 index, CBLD identity and exact source-specific static Q42 XYZ",
            "L2":"Procedural soft and viscerosomatic outlines","L3":"No molecular simulation",
            "L4":"No biological growth or disease inference","L5":"Two project reference states, no population claim",
            "L6QuantumPhysics":"Quantum parameters outside atlas scope"}
    lines += [f"  {name}: {sq(text)}" for name,text in strata.items()]
    lines += ["frames:"]
    for sex in SEXES:
        item=alignment["sourceFrames"][sex]
        lines += [f"  {sex}:",f"    source_10d_sha256: {item['member']['sha256']}",
                  f"    source_hmc_sha256: {item['bundle']['sha256']}"]
    lines += ["sections:"]
    for name,(scope,plane,label) in {**SECTIONS,**CONTROLS}.items():
        lines += [f"  {name}:",f"    label: {sq(label)}",f"    plane_abcd: {list(plane)}",
                  f"    source_sha256: {sha(male_source(attempt,scope))}"]
        if name in CONTROLS:
            lines += [f"    companion: {LINKS[name]}"]
    write_doc(run,"manifest.q42.yaml","\n".join(lines)+"\n")
    pose=alignment["pelvicCentredRigidTranslation"]
    write_doc(run,"species.md",f"""# Adult female and male coordinate crosswalk

{COPYRIGHT}  
{LICENSE} {LICENSE_URI}

The primary is the Wave 62 male integrated native somatic envelope in the original metre frame, including arms, hands,
legs and feet. The same HMC retains the actual Wave 62 female cavity-bearing trunk, both families of signed sources,
complete female registered display, all four female limb leaves, and the original landmark and frame evidence. The female
field retains trunk extent, with the four separate limb leaves adding display and measurement evidence in the same
coordinate frame. Female display has attachment seams. These are reviewed procedural teaching reference states.

Left-positive X, superior-positive Y and anterior-positive Z use metres in both source frames. Anatomical homology is
declared per source datum. For example, the male scapular-girdle acromial proxy corresponds to a true named acromial
datum in the female authoring model. Source-specific hip, knee, elbow, wrist, ankle and foot coordinates remain unchanged.
A pelvic-centred rigid translation {pose['translationM']} m has {1000*pose['FemaleTargetResidualRMSM']:.2f} mm RMS and
{1000*pose['FemaleTargetResidualMaxM']:.2f} mm maximum residual against the named female datums. The forward/inverse rigid
calculation round-trips within floating-point precision. Exact datum-to-datum displacement is applicable at the named
anchors. Measured closest boundary references are envelope projections in the original source meshes. They do not
identify internal bony surfaces or calibrate a whole-body deformation.

The native adult axial craniospinal compartment is distinct from the thoracoabdominopelvic visceral registration region.
The visceral region preserves distinct thoracic and abdominopelvic physical compartments. The scored axial control
isolates the abdominopelvic component at the 985 mm male source plane. Exact sagittal and coronal datum controls preserve
their multiple source contours and the explicitly named oblique companions isolate a single positive contour each.
The 56³ primary field spans the complete integrated male body. Named 48³ fields supply the visceral component picks.

Both rigged references carry the same stable joint-address layout. The physical native slots and CBLD identity map are
bound to exact original XYZ records in Q42. Native SKL2 encodes the identity and parent slots and carries no XYZ payload
for these authored joint descriptors. Coordinate readback is a separate, hash-bound graph operation. The fixed envelopes
and small rotation limits support a teaching reference, with clinical fits and empirical calibration outside this scope.
""")
    for name in ("element",SLUG):
        path=run/(name+".q42")
        if not path.exists():
            native(["compile","--source",run/"element.n3","--out",path,"--format","n3"],run/("compile-"+name+".log"))


def produce_overlay(run,attempt):
    inputs=[]; outputs=[]; names=[]
    def retain(key,kind,path):
        alias=f"bound-{len(inputs)}"+Path(key).suffix
        inputs.append((alias,kind,path))
        outputs.append(f'{{key:"{key}",kind:"{kind}",input:"{alias}"}}')
        names.append(key)
    primary=attempt/"seal-neural"/"export"
    retain(SLUG+".10d","10d",primary/(SLUG+".10d"))
    retain(SLUG+".sdfb","sdfb",primary/(SLUG+".sdfb"))
    for scope in SCOPES:
        cut=male_source(attempt,scope)
        retain(cut.name,"10d",cut)
        retain(scope+".sdfb","sdfb",cut.parent/(scope+".sdfb"))
        retain(f"authoring/{scope}.vibe","vibe",cut.parent.parent/"source.vibe")
    for key in SECTIONS:
        p=f"sections/{key}.json"
        retain(p,"json",attempt/"native-cuts"/"export"/p)
    for key in CONTROLS:
        p=f"diagnostics/exact/{key}.json"
        retain(p,"json",attempt/"native-cuts"/"export"/p)
    for sex in SEXES:
        for ext in (".10d",".hmc",".sdfb",".q42"):
            path=input_original(sex,ext)
            retain("frames/original/"+path.name,ext[1:],path)
        retain("frames/original/"+sex+"-element.n3","n3",PRIOR[sex]/"element.n3")
    for key in (*FEMALE_LIMBS,"bilateral-limb-registration-display"):
        path=PRIOR["female"]/"export"/"registration"/(key+".10d")
        retain("frames/female-registration/"+path.name,"10d",path)
    retain("frames/female-registration/registration-measurements.json","json",PRIOR["female"]/"registration-measurements.json")
    female=attempt/"female-native-seal"/"export"
    for name,kind in (("female-native-crosswalk.10d","10d"),("female-native-pre-rig.10d","10d"),
                      ("female-native-whole-trunk-field.sdfb","sdfb")):
        retain("frames/"+name,kind,female/name)
    for marker in sorted((attempt/"native-datum-plates"/"export").glob("*")):
        retain("frames/datum-markers/"+marker.name,marker.suffix[1:],marker)
    retain("authoring/datum-markers.vibe","vibe",attempt/"native-datum-plates"/"source.vibe")
    for name in ("source-frame-registration.json","native-cavity-connectivity.json","native-datum-marker-display-registration.json","whole-male-field-landmark-coverage.json"):
        retain("diagnostics/"+name,"json",attempt/name)
    retain("authoring/female-native-crosswalk.vibe","vibe",female.parent/"source.vibe")
    retain("authoring/native-cuts.vibe","vibe",attempt/"native-cuts"/"source.vibe")
    for name,kind in (("element.n3","n3"),("authorship.n3","n3"),("partonomy-rules.n3","n3"),
                      ("element.shacl.ttl","ttl"),("element.shex","shex"),("species.md","text"),
                      ("manifest.q42.yaml","yaml"),("ontology-labels.json","json"),("element.q42","q42"),(SLUG+".q42","q42")):
        retain(name,kind,run/name)
    vibe="\n".join([*HEADER,"let mut asset = {files:["+",\n".join(outputs)+"]};",""])
    execute_vibe(run,vibe,SLUG+".hmc",inputs)
    return names




def verify_rig(path):
    expected,addresses=rig_entries()
    data=path.read_bytes()
    table,n=unpack_from("<II",data,56)
    chunks={}
    for row in range(table,table+n*24,24):
        off,num=unpack_from("<II",data,row+4)
        chunks[data[row]]=data[off:off+num]
    skl2=chunks[16]
    major,_,length=unpack_from("<HHH",skl2,4)
    if skl2[:4]!=b"SKL2" or major!=2 or length!=len(expected):
        raise RuntimeError("Invalid native SKL2 address layout")
    slots={}
    for i,node in enumerate(expected):
        registered,node_parent=unpack_from("<QH",skl2,32+i*64)
        target=node["iri"]
        expected_parent=node.get("parent",65535)
        if q_hash(target)!=registered or node_parent!=expected_parent or target.encode() not in chunks[8]:
            raise RuntimeError(f"Failed physical joint binding {i} {target}")
        slots[target]=dict(slot=i,qHash=hex(registered),parentSlot=node_parent,exactStringTable=True)
    nquins=[]
    for chunk in chunks.values():
        for needle in re.finditer(b"CBLD",chunk):
            p=needle.start()
            if p+16>len(chunk):
                continue
            version,_,size=unpack_from("<HHI",chunk,p+4)
            if version!=1 or p+16+size>len(chunk):
                continue
            try:
                content=read_cbor(io.BytesIO(chunk[p+16:p+16+size]))
            except (ValueError,TypeError):
                continue
            if isinstance(content,dict):
                nquins+=content.get("nquins",[])
    relation=q_hash("https://qualiadb.org/ontology/kinematics#parentJoint")
    for name,row in slots.items():
        if row["parentSlot"]==65535:
            continue
        parent=expected[row["parentSlot"]]["iri"]
        if not any(n[:3]==[q_hash(name),relation,q_hash(parent)] for n in nquins):
            raise RuntimeError(f"Missing native CBLD parent joint fact: {name}")
        row["parentIRI"]=parent
        row["physicalParentNquin"]=True
    return dict(path=pin(path),entries=len(expected),nativeRigCoordinates="Not present in descriptor; use verified Q42 datum extension.",
                cbldNquinCount=len(nquins),addresses=slots)


def verify_graphs(run, rig):
    q=lambda name:"<"+NS+name+">"
    queries={
      "forward":f"SELECT ?iri ?slot ?xyz ?frame WHERE {{ ?iri {q('skl2Slot')} ?slot . "
                f"?iri {q('coordinateM')} ?xyz . ?iri {q('frame')} ?frame }}",
      "reverse":f"SELECT ?slot ?iri WHERE {{ ?iri {q('skl2Slot')} ?slot }}",
      "sections":f"SELECT ?name ?target ?sha WHERE {{ ?name {q('target')} ?target . ?name {q('sourceSHA256')} ?sha }}",
      "cavities":f"SELECT ?cavity WHERE {{ <{ASSET}> {q('namedCavity')} ?cavity }}",
      "pairs":f"SELECT ?s ?from ?to WHERE {{ ?s {q('fromDatum')} ?from . ?s {q('toDatum')} ?to }}",
    }
    docs={}
    for stem in ("element",SLUG):
        docs[stem]={}
        for key,query in queries.items():
            out=native(["sparql","--vault",run/(stem+".q42"),"--query",query,"--format","json","--limit",96],
                       run/f"sparql-{stem}-{key}.log")
            docs[stem][key]=sorted(json.loads(out.stdout)["bindings"],key=lambda row:json.dumps(row,sort_keys=True))
    actual=docs["element"]
    _,expected=rig_entries()
    board={row["?iri"]:(int(row["?slot"]),row["?xyz"],row["?frame"]) for row in actual["forward"]}
    inverse={int(row["?slot"]):row["?iri"] for row in actual["reverse"]}
    ok=(docs["element"]==docs[SLUG] and set(board)==set(expected) and len(inverse)==len(expected)
          and len(actual["sections"])==3 and len(actual["pairs"])==len(expected)//2
          and {row["?cavity"] for row in actual["cavities"]}=={cavity("neural"),cavity("visceral")})
    matches={}
    for iri, (slot,xyz,frame) in board.items():
        native_index=[part["addresses"][iri]["slot"] for part in rig.values()]
        ideal=expected[iri]
        try:
            equal=slot==ideal["slot"] and inverse[slot]==iri and json.loads(xyz)==list(ideal["point"]) and native_index==[slot,slot]
        except (ValueError,KeyError):
            equal=False
        ok &= equal
        matches[iri]=dict(pass_=equal,sourceSpecificFrame=frame,q42Address=slot,exactQ42CoordinateM=xyz,
                          packedFrameAddresses=native_index,reverseLookup=inverse.get(slot))
    for row in actual["sections"]:
        name=row["?name"].rsplit("#",1)[-1]
        scope,_,_=SECTIONS[name]
        ok &= row["?target"]==cavity(scope) and row["?sha"]==sha(run/"export"/(scope+"-section-source.10d"))
    save(run/"crosswalk-graph-rig-address-parity.json",dict(parity=ok,checkedDatums=matches,vaultQueries=docs))
    if not ok:
        raise RuntimeError("Coordinate, native address, or Q42 parity failure")


def inspect_cuts(run):
    export=run/"export"
    checks={}
    for name,(scope,plane,label) in {**SECTIONS,**CONTROLS}.items():
        path=export/("diagnostics/exact" if name in CONTROLS else "sections")/(name+".json")
        doc=json.loads(path.read_bytes())
        leaf=export/(scope+"-section-source.10d")
        contours=section_contours(decode_geometry(leaf),plane)
        labels={r["iri"] for r in doc["pick_groups"] if r["surface_region"]==2}
        positive=[row for row in contours if row["enclosedPositiveContour"]]
        if name not in CONTROLS:
            ok=(len(positive)==1 and doc["cut_wall_triangles"]>=200 and doc["lumen_triangles"]>=350
                and doc["source_sha256"]==sha(leaf) and labels=={cavity(scope)})
        else:
            ok=(len(positive)>1 and doc["source_sha256"]==sha(leaf))
        checks[name]=dict(pass_=ok, exactUnscoredControl=name in CONTROLS, label=label,plane=plane,
                          wallTriangles=doc["cut_wall_triangles"],lumenTriangles=doc["lumen_triangles"],
                          source=pin(leaf),descriptor=pin(path),positiveContours=positive,otherContours=[x for x in contours if not x["enclosedPositiveContour"]])
    passed=all(row["pass_"] for row in checks.values())
    save(run/"cavity-iri-gate.json",{"pass":passed,"cuts":checks})
    if not passed:
        raise RuntimeError("Failed native registered cut or exact control")
    return checks


def write_handoff(run,attempt,header,rig,cuts,strict,alignment):
    paths={p for p in run.rglob("*") if p.is_file() and not p.name.endswith(".lock")
           and not str(p).startswith(str(run/"strict"/"export"))}
    paths.update(p for p in (HERE/"author.py",attempt/"source-frame-registration.json",
                             attempt/"native-cavity-connectivity.json",strict))
    paths.update((attempt/"female-native-registered-preview").glob("*.png"))
    for sex in SEXES:
        paths.update(input_original(sex,ext) for ext in (".10d",".hmc",".sdfb",".q42"))
    save(HERE/"producer-handoff.json",dict(job=JOB,assetId=ASSET,producer=PRODUCER,candidateRun=str(run),
         package=pin(run/(SLUG+".hmc")),strict=pin(strict),reopenMatch=sha(strict)==sha(run/(SLUG+".hmc")),
         primary=header,rigStates=rig,sections=cuts,frameSummary=alignment["pelvicCentredRigidTranslation"],
         originalFramePins=alignment["sourceFrames"],
         cavityIriGate={"pass":all(r["pass_"] for r in cuts.values())},artifacts=[pin(p) for p in sorted(paths)],
         scope=["Exact source-mesh identity and native full-body 56³ coverage on the integrated male state.",
                "Retained female registered native trunk with its exact four companion limb leaves and full registered display. Female field covers its original trunk; assembly collection retains limb context.",
                "Two semantic registration targets; the axial conduit is separate from visceral region. The visceral target retains two genuinely separate physical source compartments, thoracic and abdominopelvic.",
                "Native physical SKL2 slots and CBLD graph identify both frame state trees. Exact coordinates and named surface witnesses are Q42 extension data, without a native joint XYZ field.",
                "Posture and sex-specific shape are two authored reference fixtures. Rigid residuals quantify inter-reference correspondence and do not imply clinical alignment or a validated population transformation."]))


def bundle_candidate(attempt):
    run=HERE/"canonical"
    run.mkdir(exist_ok=True)
    cut_stage(attempt)
    marker_stage(attempt)
    field_preview(attempt)
    model=frame_receipt(attempt)
    component_report(attempt)
    whole_field_coverage(attempt,model)
    prepare_overlay(run,attempt,model)
    names=produce_overlay(run,attempt)
    export=run/"export"
    leaf=export/(SLUG+".10d")
    header=inspect_leaf(leaf)
    original=input_original("male",".10d")
    if sha_mesh(leaf)!=sha_mesh(original) or header["meshTriangles"]<8000:
        raise RuntimeError("Selected male inline shape diverged from the verified whole-body source")
    if not all(header[k] for k in ("hasHolo","hasSdfb","hasCbld","hasSkl2")) or header["hasAref"] or header["boundaryEdges"] or header["nonmanifoldEdges"]:
        raise RuntimeError("Inline primary field or closure predicates failed")
    female=export/"frames"/"female-native-crosswalk.10d"
    if sha_mesh(female)!=sha_mesh(input_original("female",".10d")):
        raise RuntimeError("Secondary female native trunk diverged from the verified source")
    verify_hmc_members(run/(SLUG+".hmc"),export,names)
    addresses={"male":verify_rig(leaf),"female":verify_rig(female)}
    save(run/"physical-skl2-cbld-frames.json",addresses)
    verify_graphs(run,addresses)
    cuts=inspect_cuts(run)
    strict=reopen_overlay(run)
    preview_overlay(run)
    verify_overlay(run)
    validate_overlay(run)
    write_handoff(run,attempt,header,addresses,cuts,strict,model)




def marker_stage(attempt):
    rows=HEADER.copy()
    resources={}
    _,datums=rig_entries()
    for sex,tone in (("male",[0.82,0.48,0.24,1.0]),("female",[0.32,0.65,0.58,1.0])):
        parts=[]
        root=ASSET+"#"+sex+"-"
        for n,(name,row) in enumerate((item for item in datums.items() if item[0].startswith(root))):
            xyz=[round(v,8) for v in row["point"]]
            parts.append(f'{{key:"{name.rsplit("#",1)[1]}",shape:"sphere",radius:0.008,semantic_id:"{name}",'
                         f'translation:{xyz},color:{tone},shading:"smooth"}}')
        var="datums_"+sex
        rows.append(invoke(var,"manifold.sweep_assembly_profile",'{title:'+sq(sex+"-source-datum-markers")+
                           ',parts:['+",".join(parts)+"]}"))
        resources[sex+"-source-datum-markers.10d"]=var+".container_10d"
        resources[sex+"-source-datum-markers.png"]=var+".turntable_png"
    stage=attempt/"native-datum-plates"
    execute_vibe(stage,source(rows,resources),SLUG+".hmc")
    exact_markers={}
    from struct import pack
    for sex in SEXES:
        path=stage/"export"/(sex+"-source-datum-markers.10d")
        raw=path.read_bytes()
        table,n=unpack_from("<II",raw,56)
        groups={}
        for name,row in datums.items():
            if not name.startswith(ASSET+"#"+sex+"-"):
                continue
            token=pack("<Q",q_hash(name))
            hits=[]
            for entry in range(table,table+n*24,24):
                off,size=unpack_from("<II",raw,entry+4)
                if token in raw[off:off+size]:
                    hits.append(hex(raw[entry]))
            groups[name]={"addressSlot":row["slot"],"translationM":row["point"],"physicalPartTokenSections":hits}
        exact_markers[sex]=dict(markerSource=pin(path),scope="Native location diagram. The rig/Q42 crosswalk carries addressing authority.",groups=groups)
    save(attempt/"native-datum-marker-display-registration.json",exact_markers)




def whole_field_coverage(attempt,alignment):
    from itertools import product
    field=attempt/"seal-neural"/"export"/(SLUG+".sdfb")
    leaf=attempt/"seal-neural"/"export"/(SLUG+".10d")
    dims,spacing,sdf,metres,index=decode_field(field)
    low,high=metres((0,0,0)),metres(tuple(n-1 for n in dims))
    vertices,_=decode_geometry(leaf)
    assert dims==(56,56,56)
    assert all(low[i]<min(v[i] for v in vertices) and high[i]>max(v[i] for v in vertices) for i in range(3))
    checked={}
    for name,row in alignment["landmarks"].items():
        target=row["male"]["preservedPointM"]
        centre=index(target)
        around=[tuple(p) for p in product(*(range(max(0,c-1),min(d,c+2)) for c,d in zip(centre,dims)))]
        neighbors=[(dist(target,metres(p)),p) for p in around if sdf(p)<0]
        near=min(neighbors,default=None)
        checked[name]=dict(originalReferencePointM=target,nearestVoxelPointM=metres(centre),
                           nearestVoxelSignedDistanceM=sdf(centre),
                           nearbyTissueSample=None if near is None else dict(m=metres(near[1]),signedDistanceM=sdf(near[1]),offsetM=near[0]))
    for name,row in checked.items():
        if name.endswith(("-wrist","-ankle","-foot","-elbow","-knee")) and row["nearbyTissueSample"] is None:
            raise RuntimeError(f"Whole-frame field lacks nearby signed tissue for {name}")
    report=dict(source=pin(leaf),field=pin(field),dimensions=dims,axisSpacingsM=spacing,wholeBoundsM=[low,high],
                frameScope="Full native integrated male shape including arms, legs, hands, feet; female regional fields separate.",
                landmarkCoverage=checked)
    save(attempt/"whole-male-field-landmark-coverage.json",report)


if __name__=="__main__":
    mode=sys.argv[1]
    attempt=HERE/(sys.argv[2] if len(sys.argv)>2 else "native-a")
    if mode=="fields":
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs=[pool.submit(male_stage,attempt,s) for s in SCOPES]
            jobs.append(pool.submit(female_rig_stage,attempt))
            for job in jobs:
                job.result()

    if mode=="registration":
        attempt.mkdir(exist_ok=True)
        frame_receipt(attempt)
        field_preview(attempt)


    if mode=="female":
        female_rig_stage(attempt)


    if mode=="cuts":
        cut_stage(attempt)
    if mode=="topology":
        print(json.dumps(component_report(attempt)),flush=True)
    if mode=="bundle":
        bundle_candidate(attempt)

    if mode=="markers":
        marker_stage(attempt)



