"""All operations on task data run inside the provided environment."""

import asyncio
import base64
import hashlib
import json
import re
import shlex
from collections import deque
from pathlib import PurePosixPath
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .contracts import (
    VERIFY,
    constraints,
    expected_files,
    inspect_args,
    verifier_args,
)
from .workspace import INSTALL_EXCEL, allowed_path, roots_for, web_command, work_command

__all__ = [
    "VERIFY",
    "Desktop",
    "Tools",
    "View",
    "expected_files",
    "gui_command",
    "schemas",
    "view_command",
]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Work(Input):
    """Python mới mỗi lần. Dùng print. Có kind(x), keys(x), norm(s), files(folder='/app/files'), read(path), text(path), load_json(path), save(path,data), save_json(path,data), mkdir(path), pdf(path), docx(path), archive(path). Có thể import hoặc dùng sẵn json, re, math, datetime, decimal, csv, io, collections, itertools, statistics, base64, glob, os (os chỉ đọc). open(path) chỉ đọc tệp trong thư mục được cấp; ghi bằng save/save_json, không dùng open(...,'w'), json.dump hay .write. Không dùng type, exec, eval, subprocess hay mạng. Excel dùng book(path,values=False), new_book(), save_book(path,wb)."""

    source: str = Field(min_length=1, max_length=11500)


class InstallExcel(Input):
    """Cài openpyxl một lần trước khi xử lý Excel. Gọi với {} hoặc {"source":"openpyxl"}."""

    # Some models reuse the work tool's source field for a no-argument call.
    # The command stays fixed regardless of this hint.
    source: Literal["openpyxl", ""] = "openpyxl"


class Web(Input):
    """HTTP tới app trong đề, tự gắn cookie. GET trước khi ghi. Khi POST, truyền verify_url là URL đầy đủ của trang chi tiết đã đọc để tự GET kiểm tra sau ghi. Chỉ gửi form hoặc payload JSON theo giao diện ứng dụng. save dùng đường dẫn /tmp/qtech/ten_tep để tải bản đầy đủ. Dùng offset để đọc phần sau."""

    url: str = Field(max_length=2000)
    method: Literal["GET", "POST", "PATCH", "PUT", "DELETE"] = "GET"
    form: dict[str, str | int | list[str | int]] | None = None
    payload: dict | None = None
    save: str | None = None
    offset: int = Field(default=0, ge=0, le=12000000)
    verify_url: str | None = Field(default=None, max_length=2000)


class Pages(Input):
    """Đọc nhóm 2–6 URL GET đầy đủ đã thấy trong app. Để tính toán, đặt save_prefix='data' lưu nguyên từng trang vào /tmp/qtech/data_1, /tmp/qtech/data_2,... theo thứ tự, sau đó đọc bằng work. Đổi tiền tố cho nhóm mới."""

    urls: list[str] = Field(min_length=2, max_length=6)
    save_prefix: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{1,32}$")


class View(Input):
    """Xem ảnh hoặc một trang PDF trong thư mục dữ liệu được cấp hoặc /tmp/qtech. crop=[x,y,width,height] theo pixel ảnh gốc. PDF ở 140 dpi. Với PDF ưu tiên work pdf(path) để lấy chữ; view chỉ xem ảnh/chữ ký, tối đa 6 lần/trang."""

    path: str
    page: int = Field(default=1, ge=1, le=999)
    crop: list[int] | None = None


class Gallery(Input):
    """Xem cùng lúc 2-4 ảnh trong các thư mục được cấp theo thứ tự đường dẫn. Ghi lại thông tin trước khi xem nhóm mới. Muốn phóng to hoặc chọn trang PDF dùng view."""

    paths: list[str] = Field(min_length=2, max_length=4)


class FieldEntry(Input):
    x: int
    y: int
    text: str = Field(min_length=1, max_length=256)


class Fill(Input):
    """Điền các ô văn bản nhìn rõ trên ảnh desktop. Mỗi ô gồm x,y ở giữa ô và text. Tự click, Ctrl+A, nhập, chụp kết quả cả nhóm. Chưa nhấn lưu."""

    fields: list[FieldEntry] = Field(min_length=1, max_length=5)


class Desktop(Input):
    """Chụp ảnh hoặc thao tác trên desktop nhiệm vụ; mỗi thao tác tự trả ảnh mới nên không cần gọi screenshot ngay trước/sau mỗi click. Dùng pixel gốc. click, double_click cần x,y; drag cần x,y,end_x,end_y. key ví dụ Tab, Return, End, Next, Page_Up, ctrl+a. scroll dùng amount từ -10 đến 10 (dương xuống), x,y tùy chọn mặc định giữa ảnh. wait dùng amount 1..10 giây. Gọi screenshot riêng khi cần xác nhận trạng thái sau khi lưu."""

    action: Literal[
        "screenshot", "click", "double_click", "type", "key", "scroll", "wait", "drag"
    ]
    x: int | None = None
    y: int | None = None
    end_x: int | None = None
    end_y: int | None = None
    text: str | None = Field(default=None, max_length=2000)
    key: str | None = Field(default=None, max_length=50)
    amount: int = Field(default=3, ge=-10, le=10)


class Note(Input):
    """Thay sổ công việc ngắn để giữ lại các quy tắc, ID, việc đã làm, việc cần kiểm tra qua nhiều bước."""

    text: str = Field(min_length=1, max_length=2200)


class Finish(Input):
    """Hoàn tất sau khi kiểm lại tất cả đầu ra và trạng thái ứng dụng nếu có. Nêu bằng chứng cụ thể."""

    evidence: str = Field(min_length=4, max_length=1600)


def schemas(mode):
    specs = {
        "work": Work,
        "install_excel": InstallExcel,
        "view": View,
        "note": Note,
        "finish": Finish,
    }
    if mode == "web":
        specs["web"] = Web
        specs["pages"] = Pages
    if mode in ("x11", "http_gui"):
        specs["desktop"] = Desktop
        specs["fill"] = Fill
    if mode in ("files", "web"):
        specs["gallery"] = Gallery
    tools = []
    for name, model in specs.items():
        params = model.model_json_schema()
        desc = params.pop("description")
        params.pop("title", None)
        for prop in params["properties"].values():
            prop.pop("title", None)
        tools.append(
            {
                "type": "function",
                "function": {"name": name, "description": desc, "parameters": params},
            }
        )
    return specs, tools


def gui_command(mode, action):
    if isinstance(action, Fill):
        if mode not in ("x11", "http_gui"):
            raise ValueError("Điền nhóm chỉ dùng trong GUI")
        for item in action.fields:
            if re.search(r"[\x00-\x1f]", item.text):
                raise ValueError("Chỉ điền văn bản một dòng")
        if mode == "http_gui":
            acts = []
            for item in action.fields:
                for op in (
                    Desktop(action="click", x=item.x, y=item.y),
                    Desktop(action="key", key="ctrl+a"),
                    Desktop(action="type", text=item.text),
                ):
                    acts.append(http_gui_action(op))
            return shlex.join(["python3", "-I", "-c", HTTP_GUI, json.dumps(acts)])
        commands = []
        for item in action.fields:
            for op in (
                Desktop(action="click", x=item.x, y=item.y),
                Desktop(action="key", key="ctrl+a"),
                Desktop(action="type", text=item.text),
            ):
                commands.append(x11_action(op))
        return "export DISPLAY=:99; " + "".join(commands) + CAPTURE
    validate_desktop(mode, action)
    if mode == "x11":
        if action.action == "wait":
            return f"export DISPLAY=:99; sleep {action.amount} && " + CAPTURE
        return "export DISPLAY=:99; " + x11_action(action) + CAPTURE
    if mode != "http_gui":
        raise ValueError("không có desktop")
    return shlex.join(
        ["python3", "-I", "-c", HTTP_GUI, json.dumps(http_gui_action(action))]
    )


CAPTURE = "sleep 0.35 && import -window root png:- | base64 -w0"


def _key_names(key):
    parts = key.lower().split("+")
    mods = [("ctrl" if part in ("ctrl", "control") else part) for part in parts[:-1]]
    last = parts[-1]
    aliases = {
        "control": "ctrl",
        "return": "enter",
        "escape": "esc",
        "back_space": "backspace",
        "page_up": "pageup",
        "page_down": "pagedown",
        "prior": "pageup",
        "next": "pagedown",
        "minus": "-",
        "equal": "=",
    }
    if last == "plus":
        return [*mods, "shift", "="]
    return [*mods, aliases.get(last, last)]


def _x11_key(key):
    parts = key.lower().split("+")
    mods = [("ctrl" if part in ("ctrl", "control") else part) for part in parts[:-1]]
    last = parts[-1]
    names = {
        "return": "Return",
        "enter": "Return",
        "escape": "Escape",
        "esc": "Escape",
        "back_space": "BackSpace",
        "backspace": "BackSpace",
        "delete": "Delete",
        "tab": "Tab",
        "space": "space",
        "home": "Home",
        "end": "End",
        "up": "Up",
        "down": "Down",
        "left": "Left",
        "right": "Right",
        "page_up": "Prior",
        "page_down": "Next",
        "prior": "Prior",
        "next": "Next",
        "minus": "minus",
        "equal": "equal",
        "plus": "plus",
    }
    return "+".join([*mods, names.get(last, last)])


def http_gui_action(action):
    kind = action.action
    if kind == "screenshot":
        return {"type": kind}
    if kind == "wait":
        return {"type": kind, "seconds": action.amount}
    if kind == "scroll":
        return {
            "type": kind,
            "x": action.x if action.x is not None else 640,
            "y": action.y if action.y is not None else 360,
            "dy": action.amount,
        }
    if kind in ("click", "double_click"):
        return {"type": kind, "x": action.x, "y": action.y}
    if kind == "drag":
        return {
            "type": kind,
            "x": action.x,
            "y": action.y,
            "to_x": action.end_x,
            "to_y": action.end_y,
        }
    if kind == "type":
        return {"type": kind, "text": action.text}
    return {"type": kind, "keys": _key_names(action.key)}


def validate_desktop(mode, action):
    height = 800 if mode == "x11" else 720
    a = action.action
    if a in ("click", "double_click", "drag"):
        coords = [(action.x, action.y)]
        if a == "drag":
            coords.append((action.end_x, action.end_y))
        for x, y in coords:
            if x is None or y is None or not (0 <= x < 1280 and 0 <= y < height):
                raise ValueError("tọa độ ngoài ảnh")
    if a == "scroll":
        if action.x is not None and not (0 <= action.x < 1280):
            raise ValueError("tọa độ cuộn ngoài ảnh")
        if action.y is not None and not (0 <= action.y < height):
            raise ValueError("tọa độ cuộn ngoài ảnh")
    if a == "type" and not action.text or a == "key" and not action.key:
        raise ValueError("thiếu text hoặc key")
    if a == "scroll" and not action.amount:
        raise ValueError("scroll cần amount khác 0")
    if a == "wait" and action.amount <= 0:
        raise ValueError("wait cần amount dương")
    if a == "key" and not re.fullmatch(r"[a-zA-Z0-9_+-]+", action.key):
        raise ValueError("tên phím không hợp lệ")
    if a == "key" and not re.fullmatch(
        r"(?i)(?:(?:ctrl|control|shift)\+)*(?:tab|return|enter|backspace|back_space|delete|escape|esc|space|home|end|up|down|left|right|page_?up|page_?down|prior|next|plus|minus|equal|[0-9acfvxyz])|alt\+(?:left|right)",
        action.key,
    ):
        raise ValueError("Chỉ dùng phím điều hướng và nhập liệu của ứng dụng")
    if a == "key":
        names = _key_names(action.key)
        if names[-1] == "c" and {"ctrl", "shift"} <= set(names[:-1]):
            raise ValueError("tổ hợp phím bị khóa")
    if a == "type" and re.search(
        r"(?i)(?:\b(?:https?|ftp|file)://|\bjavascript:)", action.text
    ):
        raise ValueError("Không điều hướng hoặc nhập địa chỉ ngoài ứng dụng")


def x11_action(action):
    validate_desktop("x11", action)
    a = action.action
    args = []
    if a in ("click", "double_click", "drag"):
        args = ["mousemove", str(action.x), str(action.y)]
        if a == "drag":
            args += [
                "mousedown",
                "1",
                "mousemove",
                str(action.end_x),
                str(action.end_y),
                "mouseup",
                "1",
            ]
        else:
            args += ["click", "--repeat", "2" if a == "double_click" else "1", "1"]
    elif a == "type":
        args = ["type", "--delay", "18", "--", action.text]
    elif a == "key":
        args = ["key", "--clearmodifiers", _x11_key(action.key)]
    elif a == "scroll" and action.amount:
        args = [
            "click",
            "--repeat",
            str(abs(action.amount)),
            "5" if action.amount > 0 else "4",
        ]
    return shlex.join(["xdotool", *args]) + " && " if args else ""


HTTP_GUI = """
import base64,json,sys,time,urllib.request,urllib.error,pathlib
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw): return None
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
url='http://gui.local:8000/v1/'
token=pathlib.Path('/app/.gui_token').read_text().strip()
def request(path, data=None):
    req=urllib.request.Request(url+path,data=data,headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    return opener.open(req, timeout=10).read(4_500_001)
acts=json.loads(sys.argv[1])
acts=acts if isinstance(acts,list) else [acts]
notes=[]
try:
    for act in acts:
        if act['type'] == 'wait':
            time.sleep(max(1, min(10, int(act['seconds']))))
        elif act['type'] != 'screenshot':
            reply=request('action',json.dumps(act).encode())
            if len(reply)<600:
                notes.append(reply.decode(errors='replace').replace('\\n',' ')[:300])
            time.sleep(0.08)
    time.sleep(0.4)
    if notes:
        print('GUI_NOTE '+' | '.join(notes))
    print(base64.b64encode(request('screenshot')).decode())
except urllib.error.HTTPError as e:
    print('HTTP',e.code,e.read(500).decode(errors='replace').replace(token,'[redacted]'))
    sys.exit(1)
"""


def view_command(view, roots=None):
    path = PurePosixPath(view.path)
    if not allowed_path(view.path, roots or roots_for("")) or any(
        x in view.path for x in ("[", "]", "%", "\0", "\n")
    ):
        raise ValueError("đường dẫn không hợp lệ")
    if path.name in (".session", ".gui_token") or path.suffix.lower() not in {
        ".png",
        ".jpg",
        ".jpeg",
        ".tif",
        ".tiff",
        ".bmp",
        ".webp",
        ".pdf",
        ".gif",
    }:
        raise ValueError("chỉ xem PDF và tệp ảnh")
    pipe = ""
    src = str(path)
    if path.suffix.lower() == ".pdf":
        page = str(view.page)
        pipe = (
            shlex.join(
                [
                    "pdftoppm",
                    "-r",
                    "140",
                    "-f",
                    page,
                    "-l",
                    page,
                    "-singlefile",
                    "-png",
                    src,
                ]
            )
            + " | "
        )
        src = "png:-"
    args = ["convert", src]
    if view.crop is not None:
        x, y, w, h = view.crop
        if min(x, y) < 0 or min(w, h) < 1 or max(w, h, x, y) > 20000:
            raise ValueError("crop không hợp lệ")
        args += ["-crop", f"{w}x{h}+{x}+{y}", "+repage"]
    args += [
        "-resize",
        "1600x1600>",
        "-background",
        "white",
        "-alpha",
        "remove",
        "-strip",
        "png:-",
    ]
    quoted = shlex.quote(str(path))
    return (
        f'test "$(realpath -e -- {quoted})" = {quoted} && '
        + pipe
        + shlex.join(args)
        + " | base64 -w0"
    )


def bounded(s, limit=6500):
    if len(s) <= limit:
        return s
    return s[: limit * 2 // 3] + "\n[... đã rút gọn ...]\n" + s[-limit // 3 :]


def parse_output(res, image=False):
    # Docker Compose may merge stderr into stdout, including warnings before PNGs.
    stdout = res.stdout or ""
    if res.return_code:
        if image:
            return f"Không lấy được ảnh (mã {res.return_code}). " + bounded(
                "\n".join(s for s in stdout.splitlines() if len(s) < 500)
                + (res.stderr or ""),
                500,
            ), False
        return f"Lỗi {res.return_code}. " + bounded(
            stdout + "\n" + (res.stderr or "")
        ), False
    if image:
        data = next(
            (
                line.strip()
                for line in reversed(stdout.splitlines())
                if line.startswith("iVBOR")
            ),
            "",
        )
        if not data or len(data) > 6_000_000:
            return (
                "Thiếu PNG hoặc ảnh quá lớn. Thử lại bằng screenshot hoặc crop.",
                False,
            )
        try:
            png = base64.b64decode(data, validate=True)
        except ValueError:
            return "Ảnh bị cắt, lấy lại ảnh.", False
        if not (
            png.startswith(b"\x89PNG\r\n\x1a\n") and png.endswith(b"IEND\xaeB`\x82")
        ):
            return "PNG không hoàn chỉnh, lấy lại ảnh.", False
        notes = [
            line.strip()[len("GUI_NOTE ") :]
            for line in stdout.splitlines()
            if line.startswith("GUI_NOTE ")
        ]
        content = [
            {"type": "image_url", "image_url": {"url": "data:image/png;base64," + data}}
        ]
        if notes:
            content.insert(
                0,
                {
                    "type": "text",
                    "text": "Phản hồi thao tác GUI: " + " | ".join(notes)[-400:],
                },
            )
        return content, True
    return bounded(stdout + "\n" + (res.stderr or "")).strip() or "exit 0", True


class Tools:
    def __init__(self, environment, history):
        self.env = environment
        self.history = history
        self.specs, self.schemas = schemas(history.mode)
        self.paths = expected_files(history.instruction)
        self.rules = constraints(history.instruction, self.paths)
        self.roots = roots_for(history.instruction)
        self.work_ok = False
        self.web_seen = set()
        self.pages_read = set()
        self.page_prefixes = set()
        self.page_files = {}
        self.views = {}
        self.web_version = 0
        self.installed = False
        self.screen = None
        self.interacted = False
        self.confirmed = False
        self.no_change = None
        self.pending_web = None
        self.downloads = []
        self.write_attempts = 0
        self.write_log = deque(maxlen=6)
        self.latest_image = None
        self.last_page = ""
        self.evidence = ""
        self.last_critic_rejection = None

    def status(self):
        """Short facts that survive history eviction. They never authorize finish."""
        lines = []
        if self.paths:
            lines.append("Đầu ra cần kiểm tra: " + ", ".join(self.paths))
        if self.installed:
            lines.append("Excel đã sẵn sàng.")
        if self.history.mode == "web":
            lines.append(
                f"GET thành công trên {len(self.pages_read)} URL. Đã thử ghi {self.write_attempts} lần."
            )
            if self.write_log:
                lines.append(
                    "Lần gửi gần đây (đối chiếu trạng thái trước khi gửi lại): "
                    + " | ".join(self.write_log)
                )
            if self.pending_web:
                lines.append(
                    "Còn thao tác chưa xác minh. GET lại đúng đối tượng trước khi ghi tiếp."
                )
            if self.downloads:
                lines.append(
                    "Bản tải gần nhất, có thể đã cũ: "
                    + ", ".join(self.downloads[-8:])[:450]
                )
        if self.interacted and not self.confirmed:
            lines.append("Sau khi lưu, cần chụp riêng để đọc lại trạng thái.")
        return "\n".join(lines)

    async def check_outputs(self, seconds):
        """Run the fixed structural verifier, without changing evidence or tool state."""
        cmd = shlex.join(verifier_args(self.paths, self.rules))
        timeout = max(1, int(seconds) - 1)
        try:
            async with asyncio.timeout(seconds):
                result = await self.env.exec(
                    command=shlex.join(["bash", "-o", "pipefail", "-c", cmd]),
                    cwd="/app",
                    timeout_sec=timeout,
                )
        except TimeoutError:
            return "Chưa kiểm tra được tệp trong thời gian dự kiến."
        except RuntimeError as exc:
            if "command timed out" not in str(exc).lower():
                raise
            return "Chưa kiểm tra được tệp trong thời gian dự kiến."
        output, ok = parse_output(result)
        if ok:
            return (
                "Đủ cấu trúc tệp. Vẫn phải kiểm tra số liệu và trạng thái cuối theo đề."
            )
        return "Đầu ra cần sửa trước khi finish: " + bounded(output, 850)

    async def summarize(self, seconds):
        """Bounded deterministic preview of declared outputs for the independent critic."""
        if not self.paths:
            return self.status()
        cmd = shlex.join(inspect_args(self.paths))
        timeout = max(1, int(seconds) - 1)
        try:
            async with asyncio.timeout(seconds):
                result = await self.env.exec(
                    command=shlex.join(["bash", "-o", "pipefail", "-c", cmd]),
                    cwd="/app",
                    timeout_sec=timeout,
                )
        except TimeoutError:
            return "Chưa xem được tệp đầu ra trong thời gian dự kiến."
        except RuntimeError as exc:
            if "command timed out" not in str(exc).lower():
                raise
            return "Chưa xem được tệp đầu ra trong thời gian dự kiến."
        output, ok = parse_output(result)
        if ok:
            return bounded(output, 5500)
        return "Không xem được đầu ra: " + bounded(output, 500)

    async def run(self, name, raw, seconds):
        if name not in self.specs:
            return "Công cụ không được cấp", False
        if seconds < 4:
            return "Hết thời gian an toàn cho thao tác", False
        try:
            arg = self.specs[name].model_validate_json(raw)
        except ValidationError as e:
            return bounded(
                str(e.errors(include_input=False, include_url=False)), 500
            ), False
        if isinstance(arg, Note):
            self.history.notes = arg.text
            return "Đã cập nhật sổ công việc", True
        try:
            if isinstance(arg, Gallery):
                end = asyncio.get_running_loop().time() + seconds
                images = []
                for path in arg.paths:
                    left = end - asyncio.get_running_loop().time()
                    if left < 5:
                        return "Hết thời gian đọc nhóm ảnh", False
                    output, ok = await self.dispatch(View(path=path), left)
                    if not ok:
                        return output, False
                    images.extend(output)
                if sum(len(item["image_url"]["url"]) for item in images) > 9500000:
                    return "Nhóm ảnh quá lớn, chia nhỏ hoặc dùng view.", False
                return images, True
            if isinstance(arg, Pages):
                try:
                    if arg.save_prefix and len(set(arg.urls)) != len(arg.urls):
                        return "Bỏ URL trùng trước khi lưu nhóm.", False
                    entries = []
                    for i, url in enumerate(dict.fromkeys(arg.urls), 1):
                        req = Web(
                            url=url,
                            save=f"/tmp/qtech/{arg.save_prefix}_{i}"
                            if arg.save_prefix
                            else None,
                        )
                        web_command(req, self.history.instruction)
                        cached = self.page_files.get(url)
                        if cached and cached[0] != self.web_version:
                            cached = None
                        entries.append((req, cached))
                except ValueError:
                    return "Dùng URL đầy đủ thuộc dịch vụ trong đề.", False
                pending = [req for req, cached in entries if cached is None]
                if not pending:
                    lines = [
                        f"{req.url}\nĐã GET trước đó và lưu tại {cached[1]}; "
                        "dùng work đọc tệp này, không cần GET lại."
                        for req, cached in entries
                    ]
                    return "\n".join(lines), True
                if arg.save_prefix and arg.save_prefix in self.page_prefixes:
                    return (
                        (
                            f"Tiền tố {arg.save_prefix} đã dùng cho nhóm trước; "
                            "chọn tiền tố mới để không ghi đè dữ liệu."
                        ),
                        False,
                    )
                if arg.save_prefix:
                    self.page_prefixes.add(arg.save_prefix)
                end = asyncio.get_running_loop().time() + seconds
                results = []
                all_ok = True
                limit = 11000 // len(pending)
                for req, cached in entries:
                    if cached is not None:
                        results.append(
                            f"{req.url}\nĐã GET trước đó, lưu tại {cached[1]}; "
                            "dùng work đọc tệp này."
                        )
                        continue
                    left = end - asyncio.get_running_loop().time()
                    if left < 5:
                        results.append("Không đủ thời gian đọc hết nhóm.")
                        return "\n".join(results), False
                    output, ok = await self.dispatch(req, left)
                    excerpt = bounded(output, limit)
                    if len(output) > limit:
                        excerpt += (
                            "\nĐã cắt. Dùng web riêng hoặc lưu nhóm rồi đọc bằng work."
                        )
                    results.append(req.url + "\n" + excerpt)
                    all_ok = all_ok and ok
                return "\n".join(results), all_ok
            return await self.dispatch(arg, seconds)
        except TimeoutError:
            return (
                "Mất phản hồi. Đọc lại trạng thái trước khi thử tiếp, tránh ghi hai lần.",
                False,
            )
        except RuntimeError as exc:
            if "command timed out" not in str(exc).lower():
                raise
            return "Lệnh quá giờ. Cần xác minh trạng thái trước khi ghi tiếp.", False

    def guard_view(self, arg):
        pdf = arg.path.lower().endswith(".pdf")
        key = (arg.path, arg.page if pdf else 0)
        limit = 6 if pdf else 12
        count = self.views.get(key, 0) + 1
        if count > limit:
            if pdf:
                return (
                    "Đã xem trang PDF quá nhiều lần. Dùng work "
                    "`print(pdf(path))` để lấy toàn bộ chữ của trang; "
                    "không cắt lặp trang này."
                )
            return (
                "Đã xem ảnh này quá nhiều lần. Dùng ảnh đã có hoặc đổi vùng xem khác."
            )
        self.views[key] = count
        return None

    async def dispatch(self, arg, seconds):
        gui = self.history.mode in ("http_gui", "x11")
        desktop_action = (
            isinstance(arg, Fill)
            or isinstance(arg, Desktop)
            and arg.action
            not in (
                "screenshot",
                "wait",
            )
        )
        if isinstance(arg, Finish):
            if gui and not (self.interacted and self.confirmed):
                return (
                    "Cần thao tác desktop rồi chụp screenshot riêng để xác nhận đã lưu.",
                    False,
                )
            if self.history.mode == "web" and (self.pending_web or not self.web_seen):
                return "Cần đọc lại trạng thái qua web GET.", False
            if not gui and not self.work_ok and not self.web_seen:
                return "Chưa thao tác trong môi trường", False
            if not self.paths:
                self.evidence = arg.evidence
                return "Đã nhận bằng chứng thao tác.", True
            cmd = shlex.join(verifier_args(self.paths, self.rules))
        else:
            try:
                if isinstance(arg, Work):
                    cmd = work_command(arg.source, self.roots)
                elif isinstance(arg, InstallExcel):
                    if self.installed:
                        return "Excel đã sẵn sàng", True
                    cmd = INSTALL_EXCEL
                elif isinstance(arg, Web):
                    cmd = web_command(arg, self.history.instruction)
                    if arg.verify_url and (
                        arg.method == "GET"
                        or arg.verify_url not in self.pages_read
                        or urlsplit(arg.verify_url).netloc != urlsplit(arg.url).netloc
                    ):
                        return (
                            "verify_url khi ghi phải là trang đã GET cùng ứng dụng.",
                            False,
                        )
                    if arg.method != "GET":
                        host = urlsplit(arg.url).netloc
                        if host not in self.web_seen or self.pending_web:
                            return (
                                "Cần web GET kiểm tra trạng thái trước khi ghi tiếp.",
                                False,
                            )
                elif isinstance(arg, View):
                    blocked = self.guard_view(arg)
                    if blocked:
                        return blocked, False
                    cmd = view_command(arg, self.roots)
                else:
                    cmd = gui_command(self.history.mode, arg)
            except (ValueError, TypeError) as exc:
                return "Kiểm tra tham số. " + bounded(str(exc), 200), False
        previous = self.screen
        if isinstance(arg, (Desktop, Fill)):
            if desktop_action and not previous:
                return (
                    "Chụp screenshot mới để biết trạng thái trước khi thao tác.",
                    False,
                )
            if desktop_action and self.no_change == (cmd, previous):
                return "Ảnh chưa thay đổi. Chụp lại và xác minh trước khi lặp.", False
            self.screen = None
            self.confirmed = False
        if "\0" in cmd or len(cmd) > 24000:
            return "Chia nhỏ yêu cầu và bỏ ký tự null.", False
        timeout = min(60, int(seconds) - 2)
        if isinstance(arg, Web) and arg.method != "GET":
            self.pending_web = urlsplit(arg.url).netloc
            self.web_version += 1
            self.write_attempts += 1
            # Avoid persisting payloads or query strings. A sent request is not proof of a change.
            target = urlsplit(arg.verify_url or arg.url)
            action = (
                f"{self.write_attempts} {arg.method} {target.netloc}{target.path[:80]}"
            )
            self.write_log.append(action + " chưa rõ")
        started = asyncio.get_running_loop().time()
        async with asyncio.timeout(timeout + 1):
            result = await self.env.exec(
                command=shlex.join(["bash", "-o", "pipefail", "-c", cmd]),
                cwd="/app",
                timeout_sec=timeout,
            )
        output, ok = parse_output(result, isinstance(arg, (View, Desktop, Fill)))
        if isinstance(arg, (Desktop, Fill)):
            self.latest_image = output if ok else None
        if isinstance(arg, Web) and arg.method == "GET" and ok:
            self.last_page = bounded(output, 1200)
        if isinstance(arg, Web) and arg.method != "GET":
            response = re.search(r"(?m)^HTTP \d{3}\b", output)
            self.write_log[-1] = action + " " + (response[0] if response else "chưa rõ")
        if isinstance(arg, Web) and arg.verify_url:
            left = seconds - (asyncio.get_running_loop().time() - started)
            if left < 5:
                return "Cần GET kiểm tra sau khi ghi. " + output, False
            page, read_ok = await self.dispatch(Web(url=arg.verify_url), left)
            redirected = bool(re.search(r"\bHTTP 30[12378]\b", output))
            if read_ok and (ok or redirected):
                self.write_log[-1] = (
                    action
                    + " đã GET xác minh"
                    + (f" ({response[0]})" if response else "")
                )
            return (
                bounded(output, 800)
                + "\nKiểm tra sau ghi, đối chiếu trạng thái thực tế.\n"
                + page,
                (ok or redirected) and read_ok,
            )
        if not ok:
            return output, False
        if isinstance(arg, Finish):
            self.evidence = arg.evidence
            return "Đã kiểm tra cấu trúc đầu ra", True
        if isinstance(arg, Work):
            self.work_ok = True
        if isinstance(arg, InstallExcel):
            self.installed = True
        if isinstance(arg, Web) and arg.method == "GET":
            self.pages_read.add(arg.url)
            if arg.save:
                self.downloads.append(arg.save)
                self.page_files[arg.url] = (self.web_version, arg.save)
            host = urlsplit(arg.url).netloc
            self.web_seen.add(host)
            if self.pending_web == host:
                self.pending_web = None
        if isinstance(arg, (Desktop, Fill)):
            self.screen = hashlib.sha256(
                output[0]["image_url"]["url"].encode()
            ).digest()
            self.no_change = (
                (cmd, previous) if desktop_action and self.screen == previous else None
            )
            if desktop_action:
                self.interacted = (
                    self.interacted
                    or isinstance(arg, Fill)
                    or arg.action
                    in (
                        "click",
                        "double_click",
                        "key",
                        "type",
                        "drag",
                    )
                )
            else:
                self.confirmed = self.interacted
        return output, True
