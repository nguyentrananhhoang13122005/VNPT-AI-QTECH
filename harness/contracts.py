"""Infer only explicit output constraints from the current instruction."""

import json
import re
from pathlib import PurePosixPath

_CLAUSE_END = re.compile(r"[;!?\n]+|\.(?=\s|$)")
_NEGATION = re.compile(r"(?i)\b(?:không|chớ|đừng|tránh|cấm)\b")
_EXCEPTION = re.compile(r"(?i)\b(?:ngoài|ngoại trừ|trừ|không kể|miễn là|ngoại lệ)\b")
_EXAMPLE = re.compile(r"(?i)\b(?:ví dụ|chẳng hạn|thí dụ)\b")
_ACTION = re.compile(
    r"(?i)\b(?:ghi|lưu|xuất|chép|copy|đặt|đọc|dùng|tạo|sửa|xóa|xoá|mở|kiểm tra)\b"
)
_RESET = re.compile(
    r"(?i)\b(?:nhưng|tuy nhiên|thay vào đó|thay vì|ngược lại)\b"
    r"|\bhãy\b"
    r"|\b(?:và|rồi)\s+(?:cũng\s+)?(?:đọc|xem|dùng|mở|kiểm tra)\b"
    r"|\b(?:và|rồi|mà)\s+(?:cũng\s+|chỉ\s+|còn\s+)?"
    r"(?:ghi|lưu|xuất|chép|copy|đặt|tạo ra)\b"
    r"|,\s*(?:chỉ\s+)?(?:ghi|lưu|xuất|chép|copy|đặt)\b"
    r"|\b(?:đừng|chớ|tránh)\s+quên\b"
)


def _scope_before(instruction, start):
    before = instruction[:start]
    ends = list(_CLAUSE_END.finditer(before))
    scope = before[ends[-1].end() :] if ends else before
    last = 0
    for match in _RESET.finditer(scope):
        last = match.end()
    return scope[last:]


def ignored_mention(instruction, start):
    scope = _scope_before(instruction, start)
    examples = list(_EXAMPLE.finditer(scope))
    if examples and not _ACTION.search(scope[examples[-1].end() :]):
        return True
    negatives = list(_NEGATION.finditer(scope))
    if not negatives:
        return False
    return not _EXCEPTION.search(scope[negatives[-1].end() :])


def _input_workbook(instruction, output):
    candidates = []
    for match in re.finditer(
        r"/app/(?!output(?:/|$)|tests(?:/|$))[\w./-]+?\.xlsx\b",
        instruction,
        re.IGNORECASE,
    ):
        if ignored_mention(instruction, match.start()):
            continue
        candidate = match.group(0)
        if ".." in PurePosixPath(candidate).parts:
            continue
        if candidate not in candidates:
            candidates.append(candidate)
    same = [
        candidate
        for candidate in candidates
        if PurePosixPath(candidate).name == PurePosixPath(output).name
    ]
    if same:
        return same[0]
    if candidates:
        return candidates[0]
    fallback = "/app/files/" + PurePosixPath(output).name
    if any(
        not ignored_mention(instruction, match.start())
        for match in re.finditer(re.escape(fallback) + r"(?![\w.-])", instruction)
    ):
        return fallback
    return None


_WRITE_REQUEST = re.compile(
    r"(?i)\b(?:"
    r"hãy cập nhật|lập phiếu điều chỉnh|lập phiếu nhập kho|"
    r"duyệt hoặc từ chối từng phiếu chi|"
    r"tạo\s+(?:\*\*)?một(?:\*\*)?\s+đơn mới|"
    r"trả lời đúng\s+(?:\*\*)?1 thư|"
    r"duyệt với đúng số tiền|từ chối với đúng mã lý do"
    r")\b"
)


def explicit_write(instruction):
    return bool(_WRITE_REQUEST.search(instruction))


def expected_files(instruction):
    # A trailing full stop in prose isn't an extension. Keep the directory
    # prefix of /app/output/dir/<variable>, never the placeholder itself.
    names = set()
    for match in re.finditer(r"/app/output/[\w.-]+(?:/[\w.-]+)*/?", instruction):
        if ignored_mention(instruction, match.start()):
            continue
        names.add(match[0].rstrip("."))
    return sorted(
        name
        for name in names
        if ".." not in PurePosixPath(name).parts
        and name != "/app/output/"
        and (name.endswith("/") or PurePosixPath(name).suffix)
    )


def object_fields(example):
    """Scan one outer object, ignoring quoted braces, nested keys and variable IDs."""
    if not example.startswith("{"):
        return {}
    fields = {}
    depth = 0
    for match in re.finditer(r'"(?:\\.|[^"\\])*"|[{}\[\]]', example):
        token = match[0]
        if token in "{[":
            depth += 1
        elif token in "}]":
            depth -= 1
            if depth == 0:
                return fields
        elif depth == 1:
            rest = example[match.end() :].lstrip()
            if rest.startswith(":") and re.fullmatch(r'"[\w-]+"', token):
                value = rest[1:].lstrip()
                kind = "any"
                if value.startswith("["):
                    kind = "array"
                elif value.startswith("{"):
                    kind = "object"
                elif re.match(r"<[^>]*số nguyên[^>]*>", value, re.IGNORECASE):
                    kind = "integer"
                fields[token[1:-1]] = kind
    return {}


def constraints(instruction, paths):
    rules = {}
    for path in paths:
        tail = instruction.split(path, 1)[1]
        if path.endswith(".json"):
            match = re.match(
                r"[^\n]{0,380}\s*```json\s*(.*?)```", tail, re.DOTALL | re.IGNORECASE
            )
            if match and not re.search(
                r"ví dụ|tùy chọn|optional|for example",
                tail[: match.start(1)],
                re.IGNORECASE,
            ):
                fields = object_fields(match[1].strip())
                if fields:
                    rules[path] = {"fields": fields}
        elif path.endswith(".csv"):
            line = tail.split("\n", 1)[0].lower()
            if "có dòng tiêu đề" in line:
                inline = re.search(r"dòng tiêu đề\s+`([^`\n]+,[^`\n]+)`", tail)
                table = re.match(r"[^\n]*\s*\|([^\n]+)\|\s*\n\|\s*[-:]", tail)
                if inline:
                    rules[path] = {"header": inline[1].split(",")}
                elif table:
                    rules[path] = {"header": [v.strip() for v in table[1].split("|")]}
                if path in rules and "đúng một dòng dữ liệu" in line:
                    rules[path]["rows"] = 1
        elif path.endswith(".xlsx"):
            source = _input_workbook(instruction, path)
            if source and re.search(
                r"không thêm sheet|do not add sheets", instruction, re.IGNORECASE
            ):
                rules[path] = {"sheets_from": source}
    return rules


# This constant runs only with environment.exec inside the official task.
# It uses the standard library because the base image has no openpyxl.
VERIFY = r"""
import csv, json, sys, zipfile, pathlib, math
from xml.etree import ElementTree as ET
def invalid(value):
    raise ValueError(value)
def unique(pairs):
    d=dict(pairs)
    if len(d)!=len(pairs): raise ValueError("trùng khóa")
    return d
def number(text):
    n=float(text)
    return n if math.isfinite(n) else invalid('số không hữu hạn')
def sheets(z):
    workbook=ET.fromstring(z.read('xl/workbook.xml'))
    return [s.attrib['name'] for s in workbook.findall('./{*}sheets/{*}sheet')]
def check_file(name, rule):
    p=pathlib.Path(name)
    root=pathlib.Path('/app/output')
    if root.is_symlink() or p.is_symlink() or not p.resolve().is_relative_to(root):
        raise ValueError('sai phạm vi hoặc liên kết')
    if name.endswith('/'):
        if not p.is_dir(): raise ValueError('thiếu thư mục')
        if any(q.is_symlink() for q in p.rglob('*')): raise ValueError('liên kết trong thư mục')
        return
    if not p.is_file() or p.stat().st_size==0: raise ValueError('thiếu hoặc rỗng')
    suffix=p.suffix.lower()
    if suffix=='.json':
        payload=json.loads(p.read_text(encoding='utf-8-sig'),object_pairs_hook=unique,
                           parse_constant=invalid,parse_float=number)
        for key,kind in rule.get('fields',{}).items():
            if not isinstance(payload,dict) or key not in payload:
                raise ValueError('thiếu trường '+key)
            required={'integer':int,'array':list,'object':dict}.get(kind)
            if required is not None and type(payload[key]) is not required:
                raise ValueError(key+' phải đúng kiểu '+kind)
    elif suffix=='.csv':
        with p.open(encoding='utf-8-sig',newline='') as f:
            rows=csv.reader(f,strict=True)
            first=next(rows,[])
            if not first or not any(first): raise ValueError('CSV rỗng')
            if 'header' in rule and first!=rule['header']: raise ValueError('sai tiêu đề CSV')
            count=0
            for row in rows:
                count+=1
                if len(row)!=len(first): raise ValueError('sai cột CSV ở dòng '+str(rows.line_num))
            if 'rows' in rule and rule['rows']!=count: raise ValueError('sai số dòng CSV')
    elif suffix=='.xlsx':
        with zipfile.ZipFile(p) as z:
            names=sheets(z)
            pages=[n for n in z.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml')]
            if not names or len(pages)!=len(names) or z.testzip(): raise ValueError('sai cấu trúc workbook')
            for part in pages:
                with z.open(part) as f:
                    for _,el in ET.iterparse(f): el.clear()
        if 'sheets_from' in rule:
            with zipfile.ZipFile(rule['sheets_from']) as ref:
                if names!=sheets(ref): raise ValueError('đã đổi tên, số lượng hoặc thứ tự sheet')
    elif suffix=='.txt' and not p.read_text(encoding='utf-8-sig').strip():
        raise ValueError('văn bản rỗng')
rules=json.loads(sys.argv[2]) if len(sys.argv)>2 else {}
errors=[]
for name in json.loads(sys.argv[1]):
    try: check_file(name,rules.get(name,{}))
    except Exception as e: errors.append(name+': '+str(e)[:160])
print(json.dumps(errors,ensure_ascii=False))
sys.exit(bool(errors))
"""


def verifier_args(paths, rules):
    return ["python3", "-I", "-c", VERIFY, json.dumps(paths), json.dumps(rules)]


# Read-only deterministic preview of declared outputs for the independent critic.
INSPECT = r"""
import csv, json, pathlib, sys, zipfile
from xml.etree import ElementTree as ET
root=pathlib.Path('/app/output')
names=json.loads(sys.argv[1]) if len(sys.argv)>1 else []
LIMIT=6200
def clip(value,size):
    if not isinstance(value,str):
        try: text=json.dumps(value,ensure_ascii=False,default=str)
        except Exception: text=str(value)
    else: text=value
    text=' '.join(text.split())
    return text if len(text)<=size else text[:size]+'...'
def sheet_text(element):
    return ''.join(t.text or '' for t in element.findall('.//{*}t'))
def summarize(name):
    if not isinstance(name,str): return 'đường dẫn không hợp lệ'
    p=pathlib.Path(name)
    if not p.is_absolute() or '..' in p.parts: return 'đường dẫn không hợp lệ'
    rr=root.resolve()
    try: resolved=p.resolve()
    except OSError: return 'không đọc được đường dẫn'
    if root.is_symlink() or (resolved!=rr and rr not in resolved.parents):
        return 'liên kết hoặc ngoài phạm vi đầu ra'
    if p.is_symlink(): return 'liên kết không được phép'
    if not p.exists(): return 'THIẾU'
    if p.is_dir():
        items=[str(q.relative_to(p)) for q in sorted(p.rglob('*'))][:12]
        return 'thư mục; mục: '+clip(items,300)
    size=p.stat().st_size
    if size==0: return 'tệp rỗng'
    if size>8_000_000: return f'tệp lớn {size} byte'
    suffix=p.suffix.lower()
    if suffix=='.json':
        try: data=json.loads(p.read_text(encoding='utf-8-sig'))
        except Exception as e: return 'JSON lỗi: '+type(e).__name__+': '+str(e)[:140]
        if isinstance(data,dict):
            return f'JSON object {len(data)} khóa {list(data)[:15]}; mẫu: '+clip(data,650)
        if isinstance(data,list):
            return f'JSON array {len(data)} phần tử; mẫu: '+clip(data[:3],650)
        return 'JSON '+type(data).__name__+': '+clip(data,250)
    if suffix=='.csv':
        try:
            with p.open(encoding='utf-8-sig',newline='') as f:
                rows=csv.reader(f,strict=True)
                header=next(rows,[])
                count=0; first=[]; last=[]
                for row in rows:
                    count+=1
                    if len(first)<2: first.append(row)
                    last=row
            if not header or not any(header): return 'CSV rỗng hoặc thiếu tiêu đề'
            return f'CSV {count} dòng dữ liệu, {len(header)} cột, tiêu đề {clip(header,220)}, dòng mẫu {clip(first,350)} (cuối: {clip(last,160)})'
        except Exception as e:
            return 'CSV lỗi: '+type(e).__name__+': '+str(e)[:140]
    if suffix in ('.xlsx','.xlsm'):
        try:
            with zipfile.ZipFile(p) as z:
                bad=z.testzip()
                if bad: return 'XLSX zip lỗi: '+str(bad)
                wb=ET.fromstring(z.read('xl/workbook.xml'))
                sheets=[s.attrib.get('name','') for s in wb.findall('./{*}sheets/{*}sheet')]
                shared=[]
                if 'xl/sharedStrings.xml' in z.namelist():
                    ss=ET.fromstring(z.read('xl/sharedStrings.xml'))
                    shared=[sheet_text(si) for si in ss.findall('./{*}si')]
                parts=sorted(n for n in z.namelist() if n.startswith('xl/worksheets/sheet') and n.endswith('.xml'))
                previews=[]
                for part in parts[:4]:
                    ws=ET.fromstring(z.read(part))
                    dim=ws.find('./{*}dimension')
                    rows=ws.findall('./{*}sheetData/{*}row')
                    samples=[]
                    for row in rows[:3]:
                        vals=[]
                        for c in row.findall('./{*}c')[:10]:
                            t=c.attrib.get('t')
                            if t=='inlineStr':
                                value=''.join(x.text or '' for x in c.findall('.//{*}t'))
                            else:
                                v=c.find('./{*}v')
                                value=v.text if v is not None and v.text else ''
                                if t=='s' and value.isdigit() and int(value)<len(shared):
                                    value=shared[int(value)]
                            vals.append(value)
                        samples.append(vals)
                    previews.append({'part':part.rsplit('/',1)[-1],'dim':dim.attrib.get('ref') if dim is not None else '','rows':len(rows),'sample':samples})
                return f'XLSX {len(parts)} sheet {sheets}; '+clip(previews,800)
        except Exception as e:
            return 'XLSX lỗi: '+type(e).__name__+': '+str(e)[:140]
    if suffix in ('.pdf','.png','.jpg','.jpeg','.gif','.zip','.gz','.docx','.bin'):
        return f'tệp {suffix} {size} byte'
    try:
        data=p.read_text(encoding='utf-8-sig')
        return f'văn bản {len(data)} ký tự: '+clip(data,650)
    except Exception:
        return f'tệp nhị phân {size} byte'
lines=[]
for name in names:
    lines.append(str(name)+': '+summarize(name))
if not names:
    if root.is_dir():
        items=sorted(str(q.relative_to(root)) for q in root.rglob('*') if q.is_file())[:20]
        lines.append('Chưa khai báo tệp; /app/output có: '+clip(items,500))
    else:
        lines.append('Chưa khai báo tệp; /app/output chưa tồn tại')
out=[]; total=0
for line in lines:
    if total+len(line)+1>LIMIT:
        out.append('[... tóm tắt cắt bớt ...]')
        break
    out.append(line); total+=len(line)+1
print('\n'.join(out))
"""


def inspect_args(paths):
    return ["python3", "-I", "-c", INSPECT, json.dumps(paths)]
