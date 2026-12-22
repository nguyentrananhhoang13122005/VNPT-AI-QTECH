"""Infer only explicit output constraints from the current instruction."""

import json
import re
from pathlib import PurePosixPath


def expected_files(instruction):
    # A trailing full stop in prose isn't an extension. Keep the directory
    # prefix of /app/output/dir/<variable>, never the placeholder itself.
    paths = re.findall(r"/app/output/[\w.-]+(?:/[\w.-]+)*/?", instruction)
    names = {name.rstrip(".") for name in paths}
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
            source = "/app/files/" + PurePosixPath(path).name
            if source in instruction and re.search(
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
