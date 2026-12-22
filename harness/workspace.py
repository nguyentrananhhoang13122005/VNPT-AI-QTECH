"""Task capabilities. Fixed programs below run in the provided container only."""

import ast
import json
import re
import shlex
from pathlib import PurePosixPath
from urllib.parse import urlsplit

INPUT_DIRS = ("files", "chia_se", "logs", "backup", "config", "ho_so", "du_lieu_cu")
SCRATCH = "/tmp/qtech"
OUTPUT = "/app/output"


def roots_for(instruction):
    return [
        OUTPUT,
        SCRATCH,
        "/app/files",
        *[
            "/app/" + d
            for d in INPUT_DIRS
            if d != "files" and "/app/" + d + "/" in instruction
        ],
    ]


def allowed_path(path, roots):
    p = PurePosixPath(path)
    return (
        p.is_absolute()
        and ".." not in p.parts
        and not any(x.startswith(".") for x in p.parts)
        and any(p.is_relative_to(root) for root in roots)
    )


def web_origins(instruction):
    return sorted(
        set(
            re.findall(
                r"http://(?:mail|shop|erp)\.local:8080(?=[/?\s`),]|$)", instruction
            )
        )
    )


def web_command(request, instruction):
    url = request.url
    parsed = urlsplit(url)
    if (
        f"{parsed.scheme}://{parsed.netloc}" not in web_origins(instruction)
        or parsed.fragment
        or "\\" in url
        or re.search(r"[\s\x00-\x1f]", url)
    ):
        raise ValueError("Chỉ dùng đúng dịch vụ HTTP trong đề")
    if request.method != "GET" and re.search(
        r"(?i)\b(?:chỉ (?:được )?tra cứu|chỉ đọc dữ liệu|read.only task|không tạo, sửa, hủy hay xóa)\b",
        instruction,
    ):
        raise ValueError("Đề chỉ cho phép tra cứu.")
    if request.save and not allowed_path(request.save, [SCRATCH]):
        raise ValueError("Chỉ lưu bản tải xuống trong /tmp/qtech")
    if request.method == "GET" and (
        request.form is not None or request.payload is not None
    ):
        raise ValueError("GET không có body")
    if request.payload is not None and request.form is not None:
        raise ValueError("Chọn form hoặc payload JSON")
    return shlex.join(
        ["python3", "-I", "-c", WEB, request.model_dump_json(exclude_none=True)]
    )


# Absolute origins have already been checked above. A redirect never carries a cookie.
WEB = r"""
import json,sys,urllib.request as net,urllib.error,urllib.parse as parse
from pathlib import Path
class StopRedirect(net.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw): return None
args=json.loads(sys.argv[1])
cookie=Path('/app/.session').read_text().strip()
if not cookie: sys.exit('Thiếu phiên của bài')
headers={'Cookie':cookie}
body=None
if 'form' in args:
    body=parse.urlencode(args['form'],doseq=True).encode()
elif 'payload' in args:
    body=json.dumps(args['payload'],ensure_ascii=False).encode()
    headers['Content-Type']='application/json'
opener=net.build_opener(net.ProxyHandler({}),StopRedirect())
req=net.Request(args['url'],data=body,headers=headers,method=args['method'])
try:
    response=opener.open(req,timeout=15)
except urllib.error.HTTPError as error:
    response=error
except OSError as error:
    print(type(error).__name__)
    sys.exit(1)
with response:
    data=response.read(12_000_001)
    print('HTTP',response.code)
    if 300<=response.code<400:
        print('Location',response.headers.get('Location','').replace(cookie,'[redacted]')[:400])
        sys.exit(1)
    if len(data)>12_000_000:
        print('Phản hồi quá lớn')
        sys.exit(1)
    if args.get('save') and response.code<300:
        folder=Path('/tmp/qtech')
        path=Path(args['save'])
        if folder.is_symlink() or path.resolve()!=path or not path.is_relative_to(folder):
            sys.exit('Đường dẫn không hợp lệ')
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_bytes(data)
        print(str(path),len(data))
    else:
        print(data[:20000].decode('utf-8','replace').replace(cookie,'[redacted]'))
    if response.code>=400: sys.exit(1)
"""


# Allow calculations and local data transforms. Never pass free-form Bash from
# the model to the worker. Python runs in the task and only receives narrow APIs.
BLOCKED = (
    ast.ClassDef,
    ast.Global,
    ast.Nonlocal,
    ast.AsyncFunctionDef,
    ast.With,
    ast.AsyncWith,
)
FORBIDDEN = frozenset(
    [
        "open",
        "exec",
        "eval",
        "compile",
        "input",
        "globals",
        "locals",
        "vars",
        "dir",
        "type",
        "object",
        "super",
        "getattr",
        "setattr",
        "delattr",
        "breakpoint",
        "help",
        "memoryview",
    ]
)


def work_command(source, roots):
    try:
        tree = ast.parse(source)
    except (SyntaxError, RecursionError) as exc:
        raise ValueError(
            f"Kiểm tra cú pháp Python dòng {getattr(exc, 'lineno', '?')}"
        ) from None
    xlsx = False
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            raise TypeError(
                f"Dòng {node.lineno}: bỏ mọi import, kể cả trong hàm. "
                "Đã có sẵn re, json, csv, datetime và các hàm trong mô tả work. "
                "Excel dùng wb=book(path) và save_book(path,wb)."
            )
        if isinstance(node, BLOCKED):
            raise TypeError("Dùng hàm có sẵn, không import hoặc mở tiến trình")
        if isinstance(node, ast.Name):
            if (node.id.startswith("_") and node.id != "_") or node.id in FORBIDDEN:
                raise ValueError("Chỉ dùng hàm xử lý dữ liệu được cung cấp")
            if node.id in ("book", "new_book", "save_book"):
                xlsx = True
        if isinstance(node, ast.Attribute) and (
            node.attr.startswith("_")
            or node.attr
            in {
                "save",
                "format",
                "format_map",
                "dump",
                "load",
                "write_xml",
                "write",
                "tofile",
            }
        ):
            raise ValueError(
                "Thuộc tính ngoài phạm vi. Dùng save, save_book hoặc f-string"
            )
    cfg = json.dumps({"roots": roots, "xlsx": xlsx})
    command = shlex.join(["python3", "-I", "-c", WORK, cfg, source])
    if len(command) > 23000:
        raise ValueError("Chia nhỏ chương trình và lưu dữ liệu vào /tmp/qtech")
    return command


WORK = r"""
import sys, json, datetime, math, decimal, csv, io, re, statistics, collections, itertools, base64
import hashlib, html, unicodedata, tarfile, subprocess, builtins, types, xml.etree.ElementTree as ET
from pathlib import Path
cfg=json.loads(sys.argv[1])
roots=[Path(x) for x in cfg['roots']]
def path(s,writing=False):
    if type(s) is not str: raise ValueError('cần đường dẫn chuỗi')
    p=Path(s)
    if not p.is_absolute() or any(t.startswith('.') for t in p.parts) or not any(
       p.is_relative_to(base) for base in (roots[:2] if writing else roots)):
        raise ValueError('ngoài phạm vi dữ liệu được cấp')
    if p.resolve()!=p: raise ValueError('không dùng liên kết')
    return p
def files(folder='/app/files'):
    base=path(folder)
    return [str(p) for p in sorted(base.rglob('*')) if not p.is_symlink() and p.is_file() and not any(t.startswith('.') for t in p.parts)]
def read(s):
    p=path(s)
    if p.stat().st_size>64_000_000: raise ValueError('tệp quá lớn')
    return p.read_bytes()
def text(s,encoding='utf-8-sig'):
    return read(s).decode(encoding)
def save(s,data):
    p=path(s,True)
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_bytes(data.encode('utf-8') if isinstance(data,str) else data)
def mkdir(s):
    path(s,True).mkdir(parents=True,exist_ok=True)
def pdf(s):
    return subprocess.run(['pdftotext','-layout',str(path(s)),'-'],timeout=18,check=True,
      capture_output=True).stdout.decode('utf-8','replace')
def archive(s):
    out={}
    with tarfile.open(fileobj=io.BytesIO(read(s)),mode='r:*') as tf:
        total=0
        for entry in tf:
            if not entry.isfile(): continue
            total+=entry.size
            if total>100_000_000 or len(out)>5000: raise ValueError('giới hạn giải nén')
            out[entry.name]=tf.extractfile(entry).read()
    return out
def expose(module,names):
    return types.SimpleNamespace(**{k:getattr(module,k) for k in names.split()})
safe='abs all any bool bytes bytearray chr dict divmod enumerate filter float frozenset int isinstance len list map max min next ord print range reversed round set slice sorted str sum tuple zip Exception ValueError KeyError IndexError TypeError AssertionError'
ns={'__builtins__':{k:getattr(builtins,k) for k in safe.split()},
    'files':files,'text':text,'read':read,'save':save,'mkdir':mkdir,'pdf':pdf,'archive':archive,
    'json':expose(json,'loads dumps'),'csv':expose(csv,'reader writer DictReader DictWriter'),
    'io':expose(io,'StringIO BytesIO'),'re':expose(re,'search match fullmatch findall finditer split compile sub escape IGNORECASE DOTALL MULTILINE'),
    'math':expose(math,'ceil floor sqrt fsum prod isclose gcd lcm log exp pi inf'),
    'datetime':expose(datetime,'datetime date time timedelta timezone'),
    'decimal':expose(decimal,'Decimal ROUND_HALF_UP ROUND_HALF_EVEN ROUND_DOWN ROUND_UP'),
    'Decimal':decimal.Decimal,'collections':expose(collections,'Counter defaultdict deque'),
    'statistics':expose(statistics,'mean median stdev'),'itertools':expose(itertools,'chain groupby combinations permutations product'),
    'html':expose(html,'unescape escape'),'ET':expose(ET,'fromstring tostring'),
    'hashlib':expose(hashlib,'sha256 md5'),'unicodedata':expose(unicodedata,'normalize'),
    'base64':expose(base64,'b64decode b64encode')}
if cfg['xlsx']:
    try: import openpyxl
    except ImportError: sys.exit('Cần gọi install_excel một lần')
    def book(s,values=False):
        return openpyxl.load_workbook(io.BytesIO(read(s)),data_only=bool(values),keep_links=False)
    def save_book(s,wb):
        buf=io.BytesIO()
        wb.save(buf)
        save(s,buf.getvalue())
    ns.update(book=book,save_book=save_book,new_book=openpyxl.Workbook)
try:
    exec(compile(sys.argv[2],'<work>','exec'),ns,ns)
except Exception as e:
    tb=e.__traceback__
    while tb and tb.tb_frame.f_code.co_filename!='<work>': tb=tb.tb_next
    print(type(e).__name__,tb.tb_lineno if tb else '',str(e)[:400],file=sys.stderr)
    sys.exit(1)
"""

INSTALL_EXCEL = "python3 -I -m pip --isolated install --disable-pip-version-check --no-cache-dir --no-input --index-url https://pypi.org/simple openpyxl==3.1.5"
