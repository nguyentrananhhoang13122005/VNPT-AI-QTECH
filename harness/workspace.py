"""Task capabilities. Fixed programs below run in the provided container only."""

import ast
import json
import re
import shlex
from pathlib import PurePosixPath
from urllib.parse import urlsplit

from .contracts import ignored_mention

INPUT_DIRS = ("files", "chia_se", "logs", "backup", "config", "ho_so", "du_lieu_cu")
SCRATCH = "/tmp/qtech"
OUTPUT = "/app/output"


def input_roots(instruction):
    names = {
        match[1]
        for match in re.finditer(r"/app/([\w-]+)", instruction)
        if not ignored_mention(instruction, match.start())
    }
    names.difference_update({"output", "tests"})
    return ["/app/" + name for name in sorted(names)]


def roots_for(instruction):
    extra = [root for root in input_roots(instruction) if root != "/app/files"]
    return [OUTPUT, SCRATCH, "/app/files", *extra]


def allowed_path(path, roots):
    p = PurePosixPath(path)
    return (
        p.is_absolute()
        and ".." not in p.parts
        and not any(x.startswith(".") for x in p.parts)
        and any(p.is_relative_to(root) for root in roots)
    )


WEB_ORIGIN = re.compile(
    r"http://(?:[a-z0-9-]+\.)+local(?::\d+)?(?![A-Za-z0-9-:]|\.[A-Za-z0-9])",
    re.IGNORECASE,
)


def web_origins(instruction):
    return sorted({origin.lower() for origin in WEB_ORIGIN.findall(instruction)})


def web_command(request, instruction):
    if request.save and not request.save.startswith("/"):
        request = request.model_copy(
            update={"save": str(PurePosixPath(SCRATCH) / request.save)}
        )
    url = request.url
    parsed = urlsplit(url)
    if (
        f"{parsed.scheme}://{parsed.netloc}".lower() not in web_origins(instruction)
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
    if request.offset and (request.method != "GET" or request.save):
        raise ValueError("offset chỉ dùng cho GET đọc nội dung")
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
import json,sys,re,urllib.request as net,urllib.error,urllib.parse as parse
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
        page=data.decode('utf-8','replace').replace(cookie,'[redacted]')
        if 'html' in response.headers.get('Content-Type','').lower():
            page=re.sub(r'(?is)<(style|script)\b[^>]*>.*?</\1\s*>|<!--.*?-->','',page)
            page=re.sub(r'(?i)\s+(?:class|style)="[^"]*"','',page)
            page=re.sub(r'(?i)</?(?:html|body|span|b|i|strong|small|em|thead|tbody|table)\s*>','',page)
            page=re.sub(r'(?i)</?(?:td|th)\s*>',' | ',page)
            page=re.sub(r'(?i)</?(?:tr|div|li|ul|p|br|h[1-6])\s*/?>','\n',page)
            page=re.sub(r'[ \t]+',' ',page)
            page=re.sub(r'\n\s*\n','\n',page)
        pos=args.get('offset',0)
        print(page[pos:pos+6000])
        if len(page)>pos+6000: print('Còn nội dung. GET với offset',pos+6000)
    if response.code>=400: sys.exit(1)
"""


# Allow calculations and local data transforms. Never pass free-form Bash from
# the model to the worker. Python runs in the task and only receives narrow APIs.
BLOCKED = (
    ast.ClassDef,
    ast.Global,
    ast.Nonlocal,
    ast.AsyncFunctionDef,
    ast.AsyncWith,
)
SAFE_IMPORTS = frozenset(
    (
        "base64",
        "collections",
        "csv",
        "datetime",
        "decimal",
        "glob",
        "gzip",
        "hashlib",
        "html",
        "io",
        "itertools",
        "json",
        "math",
        "os",
        "re",
        "statistics",
        "unicodedata",
    )
)
FORBIDDEN = frozenset(
    [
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
HINTS = {
    "type": "Dùng kind(x) trả tên kiểu hoặc isinstance(x, dict).",
    "dir": "Xem keys() của dict hoặc in một mẫu nhỏ.",
    "getattr": "Chỉ dùng các thuộc tính dữ liệu đã biết trực tiếp.",
    "openpyxl": "Gọi install_excel rồi book(path), new_book(), save_book(path,wb).",
    "pandas": "Dùng csv.DictReader(io.StringIO(text(path))) hoặc book(path,values=True).",
    "Path": "Truyền đường dẫn dạng chuỗi cho files, text, read hoặc save.",
}


def work_command(source, roots):
    try:
        tree = ast.parse(source)
    except (SyntaxError, RecursionError) as exc:
        raise ValueError(
            f"Kiểm tra cú pháp Python dòng {getattr(exc, 'lineno', '?')}"
        ) from None
    xlsx = False
    defined = {
        n.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)
    }
    defined.update(n.arg for n in ast.walk(tree) if isinstance(n, ast.arg))
    defined.update(n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name not in SAFE_IMPORTS and alias.name != "os.path":
                    raise TypeError(
                        f"Dòng {node.lineno}: không import được {alias.name}; "
                        f"chỉ dùng {', '.join(sorted(SAFE_IMPORTS))}."
                    )
        if isinstance(node, ast.ImportFrom) and (
            node.level
            or not node.module
            or node.module.split(".")[0] not in SAFE_IMPORTS
            or any(alias.name == "*" for alias in node.names)
        ):
            names = node.module or ", ".join(a.name for a in node.names)
            raise TypeError(
                f"Dòng {node.lineno}: không import được {names}; "
                f"chỉ dùng {', '.join(sorted(SAFE_IMPORTS))}."
            )
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                defined.add(alias.asname or alias.name.split(".")[0])
        if isinstance(node, BLOCKED):
            raise TypeError("Không dùng class, global hay async; dùng hàm và vòng lặp.")
        if isinstance(node, ast.Name):
            if node.id in HINTS and (node.id in FORBIDDEN or node.id not in defined):
                raise ValueError(
                    f"Dòng {node.lineno} không có {node.id}. {HINTS[node.id]}"
                )
            if (node.id.startswith("_") and node.id != "_") or node.id in FORBIDDEN:
                raise ValueError(
                    f"Dòng {node.lineno} tên {node.id} bị cấm. Dùng hàm đã cấp."
                )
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
                "write_xml",
                "write",
                "tofile",
            }
        ):
            raise ValueError(
                f"Dòng {node.lineno} không dùng .{node.attr}. Dùng save, save_book hoặc f-string."
            )
    cfg = json.dumps({"roots": roots, "xlsx": xlsx})
    command = shlex.join(["python3", "-I", "-c", WORK, cfg, source])
    if len(command) > 23000:
        raise ValueError("Chia nhỏ chương trình và lưu dữ liệu vào /tmp/qtech")
    return command


WORK = r"""
import sys, json, datetime, math, decimal, csv, io, re, statistics, collections, itertools, base64
import gzip, hashlib, html, unicodedata, tarfile, zipfile, subprocess, builtins, types, xml.etree.ElementTree as ET
import glob as _glob, os as _os, posixpath as _pp
from pathlib import Path
cfg=json.loads(sys.argv[1])
roots=[Path(x) for x in cfg['roots']]
def path(s,writing=False):
    if type(s) is not str: raise ValueError('cần đường dẫn chuỗi')
    if s.startswith(('http://','https://')): raise ValueError('không nhận URL; tải bằng web save rồi đọc tệp trong /tmp/qtech')
    p=Path(s)
    if any(t.startswith('.') for t in p.parts): raise ValueError('không đọc tệp ẩn; dùng web hoặc desktop')
    if not p.is_absolute() or not any(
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
    data=read(s)
    if s.endswith('.gz') and data.startswith(b'\x1f\x8b'):
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as f:
            data=f.read(64_000_001)
        if len(data)>64_000_000: raise ValueError('tệp giải nén quá lớn')
    return data.decode(encoding)
def docx(s):
    with zipfile.ZipFile(io.BytesIO(read(s))) as z:
        item=z.getinfo('word/document.xml')
        if item.file_size>12_000_000: raise ValueError('văn bản quá lớn')
        tree=ET.fromstring(z.read(item))
    return '\n'.join(''.join(t.text or '' for t in p.findall('.//{*}t')) for p in tree.findall('.//{*}p'))
def save(s,data):
    p=path(s,True)
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_bytes(data.encode('utf-8') if isinstance(data,str) else data)
def load_json(s):
    return json.loads(text(s))
def save_json(s,data):
    save(s,json.dumps(data,ensure_ascii=False,allow_nan=False))
def kind(x):
    return type(x).__name__
def keys(x):
    return list(x.keys())
def norm(x):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFC',str(x))).strip()
def mkdir(s):
    path(s,True).mkdir(parents=True,exist_ok=True)
def open_read(s,mode='r',encoding=None,errors=None,newline=None):
    if type(mode) is not str or any(c in mode for c in 'wax+') or mode not in ('r','rb','rt'):
        raise ValueError('Chỉ mở đọc; ghi bằng save hoặc save_json')
    p=path(s)
    if not p.is_file(): raise FileNotFoundError(str(p))
    if p.stat().st_size>64_000_000: raise ValueError('tệp quá lớn')
    if 'b' in mode: return builtins.open(p,'rb')
    return builtins.open(p,'r',encoding=encoding or 'utf-8-sig',errors=errors,newline=newline)
def glob_files(pattern,recursive=False):
    if type(pattern) is not str: raise ValueError('cần mẫu đường dẫn chuỗi')
    out=[]
    for item in _glob.glob(pattern,recursive=recursive):
        try: p=path(item)
        except ValueError: continue
        if p.is_file(): out.append(str(p))
    return sorted(out)
def _exists(s):
    try: return path(s).exists()
    except (ValueError,OSError): return False
def _isfile(s):
    try: return path(s).is_file()
    except (ValueError,OSError): return False
def _isdir(s):
    try: return path(s).is_dir()
    except (ValueError,OSError): return False
def _listdir(s='/app'):
    p=path(s)
    return sorted(x.name for x in p.iterdir() if not x.name.startswith('.'))
def _getsize(s):
    return path(s).stat().st_size
def _stat(s):
    st=path(s).stat()
    return types.SimpleNamespace(st_size=st.st_size,st_mode=st.st_mode,st_mtime=st.st_mtime)
def _walk(top='/app'):
    if str(top)=='/app':
        for base in sorted(set(str(r) for r in roots if str(r).startswith('/app/'))):
            if _isdir(base):
                yield from _walk(base)
        return
    base=path(top)
    for root,dirs,files_ in _os.walk(base):
        dirs[:]=sorted(d for d in dirs if not d.startswith('.') and not (Path(root)/d).is_symlink())
        files_[:]=sorted(f for f in files_ if not f.startswith('.') and not (Path(root)/f).is_symlink())
        yield root,dirs,files_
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
glob_ns=types.SimpleNamespace(glob=glob_files)
os_ns=types.SimpleNamespace(
    path=types.SimpleNamespace(exists=_exists,isfile=_isfile,isdir=_isdir,join=_pp.join,basename=_pp.basename,dirname=_pp.dirname,getsize=_getsize),
    listdir=_listdir,walk=_walk,stat=_stat,makedirs=mkdir,mkdir=mkdir)
imports={'json':json,'re':re,'math':math,'datetime':datetime,'decimal':decimal,'csv':csv,'io':expose(io,'StringIO BytesIO'),
    'collections':collections,'itertools':itertools,'statistics':statistics,'html':html,
    'hashlib':hashlib,'unicodedata':unicodedata,'base64':base64,'glob':glob_ns,'os':os_ns,
    'gzip':expose(gzip,'GzipFile compress decompress'),
    'os.path':os_ns.path}
def safe_import(name,globals=None,locals=None,fromlist=(),level=0):
    if level: raise ImportError('Không dùng import tương đối')
    if name=='os.path': return os_ns.path if fromlist else os_ns
    module=imports.get(name)
    if module is None:
        raise ImportError('Chỉ import được: '+', '.join(sorted(imports)))
    return module
safe='abs all any bool bytes bytearray chr dict divmod enumerate filter float frozenset int isinstance iter len list map max min next ord pow print range repr reversed round set slice sorted str sum tuple zip Exception ValueError KeyError IndexError TypeError AssertionError StopIteration UnicodeDecodeError FileNotFoundError ImportError AttributeError ZeroDivisionError OverflowError'
ns={'__builtins__':{k:getattr(builtins,k) for k in safe.split()},
    'kind':kind,'keys':keys,'norm':norm,'load_json':load_json,'save_json':save_json,
    'files':files,'text':text,'read':read,'save':save,'mkdir':mkdir,'pdf':pdf,'archive':archive,'docx':docx,
    'json':expose(json,'load loads dump dumps'),'csv':expose(csv,'reader writer DictReader DictWriter'),
    'io':expose(io,'StringIO BytesIO'),'re':expose(re,'search match fullmatch findall finditer split compile sub subn escape IGNORECASE DOTALL MULTILINE I S M'),
    'math':expose(math,'ceil floor sqrt fsum prod isclose gcd lcm log exp pi inf'),
    'datetime':expose(datetime,'datetime date time timedelta timezone UTC'),
    'decimal':expose(decimal,'Decimal ROUND_HALF_UP ROUND_HALF_EVEN ROUND_DOWN ROUND_UP ROUND_CEILING ROUND_FLOOR ROUND_HALF_DOWN'),
    'Decimal':decimal.Decimal,'collections':expose(collections,'Counter defaultdict deque'),
    'statistics':expose(statistics,'mean median stdev'),'itertools':expose(itertools,'chain groupby combinations permutations product'),
    'html':expose(html,'unescape escape'),'ET':expose(ET,'fromstring tostring'),
    'hashlib':expose(hashlib,'sha256 md5'),'unicodedata':expose(unicodedata,'normalize combining category'),
    'base64':expose(base64,'b64decode b64encode'),'glob':glob_ns,'os':os_ns}
ns['__builtins__']['open']=open_read
ns['__builtins__']['__import__']=safe_import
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
    line=0
    while tb:
        if tb.tb_frame.f_code.co_filename=='<work>': line=tb.tb_lineno
        tb=tb.tb_next
    hints={NameError:'Mỗi bước work chạy mới, đọc lại dữ liệu đã lưu.',
           KeyError:'In keys() và một mẫu thực tế trước khi truy cập.',
           FileNotFoundError:'Dùng files(folder) kiểm tra đường dẫn.',
           json.JSONDecodeError:'Kiểm tra đầu tệp với text(path)[:200].'}
    print(type(e).__name__,line,str(e)[:400],hints.get(type(e),''),file=sys.stderr)
    sys.exit(1)
"""

INSTALL_EXCEL = "python3 -I -m pip --isolated install --disable-pip-version-check --no-cache-dir --no-input --index-url https://pypi.org/simple openpyxl==3.1.5"
