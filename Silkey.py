import os
import shutil
import sys

ON_WINDOWS = sys.platform == "win32"


def resource_path(relative_path):
    # PyInstaller 実行時は展開先、通常実行時はこのファイルの場所を基準にする
    base = getattr(sys, "_MEIPASS", None) or os.path.dirname(
        os.path.abspath(__file__)
    )
    return os.path.join(base, relative_path)


if not ON_WINDOWS:
    # [WSL・未使用] WSLg 向けの設定。Windows では不要なので設定しない。
    os.environ["LIBGL_ALWAYS_SOFTWARE"] = "1"
    os.environ["XCURSOR_SIZE"] = "12"

import html
import math
import re
import subprocess
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

try:
    from PIL import Image as _PILImage
except ImportError:
    # Pillow がない環境では Qt の縮小にフォールバックする。
    _PILImage = None


def _scale_pixmap(pixmap, w, h):
    """表示サイズへの縮小。Pillow があれば LANCZOS、なければ Qt の縮小。
    Qt の縮小だけだと文字のエッジが少しにじむため、Pillow が
    あるときはそちらを優先する。失敗したら Qt にフォールバックする。"""
    if _PILImage is not None:
        try:
            img = pixmap.toImage().convertToFormat(QImage.Format_RGB888)
            pil = _PILImage.frombytes(
                "RGB",
                (img.width(), img.height()),
                img.bits().tobytes(),
                "raw",
                "RGB",
                img.bytesPerLine(),
            )
            scale = min(w / img.width(), h / img.height())
            nw = max(1, round(img.width() * scale))
            nh = max(1, round(img.height() * scale))
            resized = pil.resize((nw, nh), _PILImage.LANCZOS)
            out = QImage(
                resized.tobytes(),
                resized.width,
                resized.height,
                resized.width * 3,
                QImage.Format_RGB888,
            ).copy()
            return QPixmap.fromImage(out)
        except Exception:
            # 変換に失敗したら Qt の縮小にフォールバックする。
            # 拡大表示が開けなくなるより、少し柔らかい絵のほうがまし。
            return pixmap.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return pixmap.scaled(w, h, Qt.KeepAspectRatio, Qt.SmoothTransformation)

from PySide6.QtCore import (
    QCoreApplication, QDir, QObject, QPoint, QPointF, QRect, QRectF,
    QRunnable, QSettings, QSize, Qt, QThreadPool, QTimer, Signal,
)
from PySide6.QtGui import (
    QBrush, QColor, QIcon, QImage, QImageReader,
    QPainter, QPen, QPixmap, QPolygonF,
)
from PySide6.QtWidgets import (
    QApplication, QDialog, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QMainWindow, QMenu, QMessageBox, QPushButton,
    QScrollArea, QSizePolicy,
    QSplitter, QStyle, QTreeView, QVBoxLayout, QWidget,
)

try:
    from PySide6.QtGui import QFileSystemModel
except ImportError:
    from PySide6.QtWidgets import QFileSystemModel

IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif")
VIDEO_EXTS = (".avi", ".mkv", ".mp4", ".wmv", ".mpg", ".mpeg", ".mov", ".m4v", ".webm", ".flv", ".ts", ".m2ts", ".mts", ".3gp", ".m3u8")
VLC_PATHS = (
    r"C:\Program Files\VideoLAN\VLC\vlc.exe",
    r"C:\Program Files (x86)\VideoLAN\VLC\vlc.exe",
)
COLUMNS = 4
BATCH_SIZE = 20
MIN_CARD_W = 120
GRID_SPACING = 10
GRID_MARGIN = 10
SCAN_WORKERS = max(1, min(4, os.cpu_count() or 2))
CHUNK_INTERVAL = 0.1
# v3.2: カードのタイトル表示は3行 (品番ラベル1行 + このラベル2行)。
# このラベルはタイトル1行 + 出演者1行で、高さは2行分 (18px x 2)。
TITLE_H = 36
WIN_MOUNT = "/mnt"  # [WSL・未使用] _wsl_candidates 専用

if ON_WINDOWS:
    import ctypes
    import winreg
    from ctypes import wintypes

    _WNDENUMPROC = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
    )

STYLE = """
#central, #grid { background-color: #0F172A; }
QScrollArea { background-color: #0F172A; border: none; }
#topbar { background-color: #1E293B; }
#topbar QLabel { background: transparent; font-size: 11px; font-weight: bold; }
#tag { color: #38BDF8; }
#path { color: #F8FAFC; }
#status { color: #94A3B8; }
#empty { color: #64748B; font-size: 14px; padding: 20px; }
QSplitter::handle { background-color: #334155; width: 4px; }
QTreeView { background-color: #0F172A; color: #F8FAFC; border: none; font-size: 11px; }
QTreeView::item { padding: 2px; }
QTreeView::item:selected { background-color: #2563EB; color: #FFFFFF; }
QMenu { background-color: #1E293B; color: #F8FAFC; border: 1px solid #334155; }
QMenu::item { padding: 5px 24px; }
QMenu::item:selected { background-color: #2563EB; }
QToolTip { background-color: #1E293B; color: #F8FAFC; border: 1px solid #334155; }

#toggle, #exit, #play, #popup_btn {
    color: #FFFFFF; font-weight: bold; border: none; border-radius: 3px;
}
#toggle { background-color: #334155; padding: 4px 8px; font-size: 11px; text-align: left; }
#toggle:hover { background-color: #475569; }
#reload { background-color: #334155; border: none; border-radius: 3px; padding: 4px 8px; }
#reload:hover { background-color: #475569; }
#reload:pressed { background-color: #1E293B; }
/* v3.7: 動画なしフォルダもカード表示するトグル。
   ON のときは動画なしカードのピンク枠と同系色にする。 */
#toggle_cards {
    background-color: #334155; color: #FFFFFF; font-weight: bold;
    border: none; border-radius: 3px; padding: 4px 10px; font-size: 11px;
}
#toggle_cards:hover { background-color: #475569; }
#toggle_cards:checked { background-color: #DB2777; }
#toggle_cards:checked:hover { background-color: #EC4899; }
QDialog { background-color: #1E293B; color: #F8FAFC; }
QDialog QLabel { color: #F8FAFC; background: transparent; }
QLineEdit {
    background-color: #0F172A; color: #F8FAFC;
    border: 1px solid #475569; border-radius: 3px; padding: 5px;
}
QLineEdit:focus { border: 1px solid #38BDF8; }
#exit { background-color: #EF4444; padding: 4px 12px; }
#exit:hover { background-color: #DC2626; }
#exit:pressed { background-color: #B91C1C; padding-top: 6px; padding-bottom: 2px; }
#play { background-color: #0D9488; padding: 5px; }
#play:hover { background-color: #0F766E; }
#play:pressed { background-color: #115E59; padding-top: 7px; padding-bottom: 3px; }
#play:disabled { background-color: #475569; color: #94A3B8; }
/* v3.7: 拡大画面の前後ボタンは品番の水色 (#38BDF8) と同系の青で
   色付けし、黒い拡大画面でも目立つようにする。再生ボタンの
   青緑 (#0D9488) とは色味を分けて、役割の違いも分かるように。 */
#popup_btn { background-color: #0284C7; padding: 6px 12px; font-size: 14px; }
#popup_btn:hover { background-color: #0EA5E9; }
#popup_btn:pressed { background-color: #0369A1; padding-top: 8px; padding-bottom: 4px; }
#popup_btn:disabled { background-color: #1E293B; color: #64748B; }

#card { background-color: #1E293B; border: 1px solid #334155; border-radius: 4px; }
#model { color: #38BDF8; font-weight: bold; font-size: 11px; }
#title { color: #F8FAFC; font-size: 10px; }
#thumb { background-color: #0F172A; border: 1px inset #334155; color: #64748B; }
#card[broken="true"] { border: 1px solid #B45309; }
/* v3.7: 動画のないフォルダのカードはピンク枠で区別する。 */
#card[no_video="true"] { border: 2px solid #EC4899; }
#thumb_no_video {
    background-color: #2B1220; border: 1px solid #EC4899;
    color: #F9A8D4; font-size: 13px; font-weight: bold;
}
#thumb_broken {
    background-color: #2B1D14; border: 1px solid #B45309;
    color: #FBBF24; font-size: 12px; font-weight: bold;
}
"""

_SPLIT_RE = re.compile(r"[\s\x80-\U0010FFFF]")

# v3.2: 出演者はフォルダ名の末尾にある ( ) または （ ）で括られた部分。
# 後ろからスキャンし、閉じ括弧の後に文字があれば出演者なしとする。
# それより前の括弧はタイトルの一部として残る。中身が複数人の場合は
# スペースや 、・などで区切られているが、そのまま1行で表示する。
_PERF_RE = re.compile(r"[（(]([^）)]*)[）)]")

# v3.6: リンク (.lnk) の名前の末尾にある「 - ショートカット」
# (区切りなしの「ショートカット」も) は Windows が付けた印。
# タイトルとして解析する前に取り除き、出演者の後ろに緑で表示する。
_SHORTCUT_RE = re.compile(r"\s*[-‐－]?\s*ショートカット$")


def strip_shortcut_suffix(raw):
    """末尾の「 - ショートカット」/「ショートカット」を取り除く。

    (名前, 取り除いたか) を返す。リンクのときだけ使うこと。
    普通のフォルダ名がたまたま「ショートカット」で終わる場合には
    適用しない (呼び出し側でリンクかどうかを判定する)。
    """
    m = _SHORTCUT_RE.search(raw)
    if not m:
        return raw, False
    return raw[: m.start()].strip(), True


def parse_folder_name(raw):
    """フォルダ名を (品番, タイトル, 出演者) に分ける。

    出演者は末尾の括弧で括られた部分 (全角・半角どちらも可)。
    括弧の後に文字があれば出演者なしとし、括弧もタイトルの一部になる。
    それより前の括弧はタイトルの一部として残る。括弧を除いた残りから、
    先頭のASCIIトークンを品番、それ以外をタイトルとする
    (従来の split_title と同じ決まり)。
    """
    t = raw.replace("\r", " ").replace("\n", " ").strip()
    if not t:
        return "（なし）", "（タイトルなし）", ""
    matches = list(_PERF_RE.finditer(t))
    if matches and matches[-1].end() == len(t):
        last = matches[-1]
        performers = last.group(1).strip()
        rest = (t[: last.start()] + " " + t[last.end() :]).strip()
    else:
        performers = ""
        rest = t
    if not rest:
        return "", "（タイトルなし）", performers
    m = _SPLIT_RE.search(rest)
    idx = m.start() if m else len(rest)
    if idx == 0:
        return "", rest, performers
    model, title = rest[:idx].strip(), rest[idx:].strip()
    if not model:
        return "", rest, performers
    return model, title or "（タイトルなし）", performers


def split_title(raw):
    """先頭のASCIIトークンを品番、それ以外をタイトルとする。"""
    model, title, _ = parse_folder_name(raw)
    return model, title


# v3.7: フォルダ名編集。Windows のファイル名に使えない文字と、
# Silkey の命名ルール「品番 タイトル(出演者)」への適合を分けて見る。
# 括弧は半角 ()、区切りは半角スペースにそろえる。
_INVALID_NAME_CHARS = '\\/:*?"<>|'
_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def _normalize_name_part(text):
    return (
        (text or "")
        .replace("（", "(")
        .replace("）", ")")
        .replace("　", " ")
        .strip()
    )


def build_folder_name(model, title, performers):
    """品番・タイトル・出演者からフォルダ名を組み立てる。

    区切りは半角スペース、出演者の括弧は半角 () にそろえる。
    空の項目は省く (その場合は validate 側で警告になる)。
    """
    model = _normalize_name_part(model)
    title = _normalize_name_part(title)
    performers = _normalize_name_part(performers)
    # 出演者欄に括弧まで書かれていたら外側の括弧は外す。
    if performers.startswith("(") and performers.endswith(")"):
        performers = performers[1:-1].strip()
    parts = [p for p in (model, title) if p]
    name = " ".join(parts)
    if performers:
        # 出演者の括弧の前に区切りスペースは置かない。
        name = f"{name}({performers})" if name else f"({performers})"
    return name


def validate_folder_name(model, title, performers):
    """(エラー一覧, 警告一覧) を返す。

    エラーはフォルダ名として使えないもの (変更不可)。
    警告は命名ルールに合っていないもの (確認のうえ変更可)。
    """
    model = _normalize_name_part(model)
    title = _normalize_name_part(title)
    performers = _normalize_name_part(performers)
    if performers.startswith("(") and performers.endswith(")"):
        performers = performers[1:-1].strip()
    name = build_folder_name(model, title, performers)
    errors, warnings = [], []

    bad = sorted({c for c in name if c in _INVALID_NAME_CHARS or ord(c) < 32})
    if bad:
        errors.append(
            "フォルダ名に使えない文字が含まれています: " + " ".join(bad)
        )
    if not name:
        errors.append("フォルダ名が空です。")
    if name.endswith((".", " ")):
        errors.append("フォルダ名の末尾にピリオドやスペースは使えません。")
    if name.split(".")[0].upper() in _RESERVED_NAMES:
        errors.append("Windows の予約名はフォルダ名に使えません。")
    if len(name) > 255:
        errors.append("フォルダ名が長すぎます (255文字まで)。")

    if not model:
        warnings.append("品番が空です。")
    elif any(c.isspace() for c in model) or not model.isascii():
        warnings.append("品番はスペースのない半角文字が命名ルールです。")
    if "(" in model or ")" in model:
        warnings.append("品番に括弧が含まれています。")
    if not title:
        warnings.append("タイトルが空です。")
    if "(" in performers or ")" in performers:
        warnings.append("出演者に括弧が含まれています。")
    # 組み立てた名前を読み直して、元の3項目に戻るか確かめる。
    # 戻らない場合は、カード表示で意図と違う分け方になる。
    if name and not errors:
        m2, t2, p2 = parse_folder_name(name)
        if (m2, t2, p2) != (
            model,
            title or "（タイトルなし）",
            performers,
        ):
            warnings.append(
                "この名前では、カード表示で品番・タイトル・出演者が"
                "入力と違う分け方になる可能性があります。"
            )
    return errors, warnings


def make_reload_icon(size=18, dpr=1.0, color="#F8FAFC"):
    px = int(size * dpr)
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    u = px / 18.0
    c = QPointF(px / 2, px / 2)
    r = 6.0 * u
    pen = QPen(QColor(color))
    pen.setWidthF(1.9 * u)
    pen.setCapStyle(Qt.RoundCap)
    p.setPen(pen)
    p.drawArc(QRectF(c.x() - r, c.y() - r, 2 * r, 2 * r), 60 * 16, -300 * 16)
    th = math.radians(120)
    end = QPointF(c.x() + r * math.cos(th), c.y() - r * math.sin(th))
    tx, ty = math.sin(th), math.cos(th)
    nx, ny = -ty, tx
    h, w = 4.2 * u, 3.4 * u
    tip = QPointF(end.x() + tx * h, end.y() + ty * h)
    b1 = QPointF(end.x() + nx * w, end.y() + ny * w)
    b2 = QPointF(end.x() - nx * w, end.y() - ny * w)
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(QColor(color)))
    p.drawPolygon(QPolygonF([tip, b1, b2]))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return QIcon(pm)


@lru_cache(maxsize=1)
def _is_wsl():
    """WSL上で動いているか。純Linuxでは False。"""
    if ON_WINDOWS:
        return False
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        with open("/proc/sys/kernel/osrelease", encoding="utf-8") as f:
            rel = f.read().lower()
        if "microsoft" in rel or "wsl" in rel:
            return True
    except OSError:
        pass
    return os.path.exists("/mnt/c")


def to_win_path(path):
    if ON_WINDOWS:
        return os.path.abspath(path)
    if not _is_wsl():
        # 純Linux: wslpath は無いので変換せず Linux パスのまま返す。
        # 修正前は FileNotFoundError になり再生・コピー・フォルダ開くが全滅した。
        return os.path.abspath(path)
    return subprocess.run(
        ["wslpath", "-w", os.path.abspath(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()


_vlc_cache = None


def _vlc_from_registry():
    hives = (
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
        (winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
        (winreg.HKEY_CURRENT_USER, 0),
    )
    for hive, view in hives:
        try:
            with winreg.OpenKey(
                hive, r"SOFTWARE\VideoLAN\VLC", 0, winreg.KEY_READ | view
            ) as k:
                inst_dir = winreg.QueryValueEx(k, "InstallDir")[0]
                p = os.path.join(inst_dir, "vlc.exe")
        except OSError:
            continue
        if os.path.exists(p):
            return p
    return None


def find_vlc():
    """VLC の実行ファイルを探す。見つかった場合のみキャッシュする。"""
    global _vlc_cache
    if _vlc_cache:
        return _vlc_cache
    if ON_WINDOWS:
        local = os.path.join(
            os.environ.get("LOCALAPPDATA", ""),
            "Programs", "VideoLAN", "VLC", "vlc.exe",
        )
        found = next(
            (p for p in (*VLC_PATHS, local) if os.path.exists(p)), None
        ) or _vlc_from_registry()
    elif _is_wsl():
        found = next(
            (
                "/mnt/c/" + p[3:].replace("\\", "/")
                for p in VLC_PATHS
                if os.path.exists("/mnt/c/" + p[3:].replace("\\", "/"))
            ),
            None,
        )
    else:
        found = shutil.which("vlc")
    if found:
        _vlc_cache = found
    return found


@lru_cache(maxsize=1)
def _win_api():
    u = ctypes.WinDLL("user32", use_last_error=True)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    H, UINT, INT = wintypes.HWND, wintypes.UINT, ctypes.c_int
    u.IsWindowVisible.argtypes = [H]
    u.IsIconic.argtypes = [H]
    u.GetWindow.argtypes = [H, UINT]
    u.GetWindow.restype = H
    u.GetWindowTextLengthW.argtypes = [H]
    u.GetWindowThreadProcessId.argtypes = [
        H, ctypes.POINTER(wintypes.DWORD)
    ]
    u.ShowWindow.argtypes = [H, INT]
    u.SetForegroundWindow.argtypes = [H]
    u.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
    u.SetWindowPos.argtypes = [H, H, INT, INT, INT, INT, UINT]
    u.EnumWindows.argtypes = [_WNDENUMPROC, wintypes.LPARAM]
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD,
        wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD),
    ]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    return u, k


def allow_foreground():
    if not ON_WINDOWS:
        return
    _win_api()[0].AllowSetForegroundWindow(0xFFFFFFFF)


def vlc_windows():
    if not ON_WINDOWS:
        return []
    u, k = _win_api()
    found = []

    def cb(hwnd, _):
        if (
            u.IsWindowVisible(hwnd)
            and not u.GetWindow(hwnd, 4)
            and u.GetWindowTextLengthW(hwnd)
        ):
            pid = wintypes.DWORD()
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            h = k.OpenProcess(0x1000, False, pid.value)
            if h:
                try:
                    buf = ctypes.create_unicode_buffer(1024)
                    n = wintypes.DWORD(len(buf))
                    if (
                        k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n))
                        and os.path.basename(buf.value).lower() == "vlc.exe"
                    ):
                        found.append((hwnd, pid.value))
                finally:
                    k.CloseHandle(h)
        return True

    cb_proc = _WNDENUMPROC(cb)
    u.EnumWindows(cb_proc, 0)
    return found


def bring_to_front(hwnd):
    if not ON_WINDOWS:
        return
    u, _ = _win_api()
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
    if not u.SetForegroundWindow(hwnd):
        flags = 0x0001 | 0x0002 | 0x0010
        u.SetWindowPos(hwnd, ctypes.c_void_p(-1), 0, 0, 0, 0, flags)
        u.SetWindowPos(hwnd, ctypes.c_void_p(-2), 0, 0, 0, 0, flags)


_LNK_FLAGS = (
    "IDList", "LinkInfo", "Name", "RelativePath",
    "WorkingDir", "Arguments", "IconLocation", "Unicode",
)


def _cstr(buf, off, wide):
    if not 0 < off < len(buf):
        return ""
    if wide:
        end = off
        while end + 1 < len(buf) and buf[end:end + 2] != b"\0\0":
            end += 2
        return buf[off:end].decode("utf-16le", "replace")
    end = buf.find(b"\0", off)
    return buf[off:end if end >= 0 else None].decode("cp932", "replace")


def read_lnk(lnk_path):
    try:
        o_bin = getattr(os, "O_BINARY", 0)
        fd = os.open(lnk_path, os.O_RDONLY | o_bin)
        try:
            d = os.read(fd, 1 << 20)
        finally:
            os.close(fd)
    except OSError as e:
        hint = "（ショートカット自身のファイル名が長すぎる）" if e.errno == 36 else ""
        return {"error": f"読み込めない: {e}{hint}"}

    u32 = lambda buf, o: int.from_bytes(buf[o:o + 4], "little")
    if len(d) < 0x4C or u32(d, 0) != 0x4C:
        return {"error": ".lnk 形式ではない/壊れている"}
    flags = u32(d, 0x14)
    res = {"flags": [n for i, n in enumerate(_LNK_FLAGS) if flags >> i & 1]}
    pos = 0x4C
    if flags & 0x01:
        if pos + 2 > len(d):
            res["error"] = "IDList が壊れている"
            return res
        pos += 2 + int.from_bytes(d[pos:pos + 2], "little")
    if not flags & 0x02:
        res["error"] = "LinkInfo なし"
        return res
    if pos >= len(d):
        res["error"] = "LinkInfo が壊れている"
        return res
    info = d[pos:]
    if len(info) < 28:
        res["error"] = "LinkInfo が壊れている"
        return res

    header_size, lflags = u32(info, 4), u32(info, 8)
    wide_hdr = header_size >= 0x24 and len(info) >= 36
    suffix = (
        _cstr(info, u32(info, 32), True)
        if wide_hdr and u32(info, 32)
        else _cstr(info, u32(info, 24), False)
    )
    res["suffix"] = suffix

    if lflags & 0x01:
        base = (
            _cstr(info, u32(info, 28), True)
            if wide_hdr and u32(info, 28)
            else _cstr(info, u32(info, 16), False)
        )
        res["local_base"] = base
        if base:
            res["target"] = (
                base.rstrip("\\") + "\\" + suffix if suffix else base
            )

    if lflags & 0x02 and u32(info, 20):
        net_off = u32(info, 20)
        if net_off < len(info):
            net = info[net_off:]
            if len(net) >= 20:
                name_off = u32(net, 8)
                wide_net = (
                    name_off > 0x14 and len(net) >= 24 and u32(net, 20)
                )
                name = (
                    _cstr(net, u32(net, 20), True)
                    if wide_net
                    else _cstr(net, name_off, False)
                )
                res["net_name"] = name
                if u32(net, 4) & 0x01 and u32(net, 12):
                    dev_wide = len(net) >= 28 and bool(u32(net, 24))
                    dev_off = u32(net, 24) if dev_wide else u32(net, 12)
                    res["net_device"] = _cstr(net, dev_off, dev_wide)
                if name:
                    res["net_target"] = (
                        name.rstrip("\\") + "\\" + suffix if suffix else name
                    )

    if "target" not in res and "net_target" not in res:
        res["error"] = "リンク先パスを取り出せない"
    return res


def _wsl_candidates(win_path):
    if ON_WINDOWS:
        yield win_path
        return
    if os.path.exists(win_path):
        yield win_path
    simple = None
    m = re.match(r"^([A-Za-z]):[\\/]*(.*)$", win_path)
    if m:
        drive = m.group(1).lower()
        rest = m.group(2).replace("\\", "/")
        simple = f"{WIN_MOUNT}/{drive}/{rest}"
        yield simple
    try:
        p = subprocess.run(
            ["wslpath", "-u", win_path],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except Exception:
        return
    if p and p != simple:
        yield p


def _find_media(path):
    """フォルダ直下から動画と画像を1つずつ選ぶ。"""
    video = image = vkey = ikey = None
    with os.scandir(path) as it:
        for e in it:
            n = e.name.lower()
            if n.startswith(".") or not e.is_file():
                continue
            if n.endswith(VIDEO_EXTS):
                if vkey is None or n < vkey:
                    vkey, video = n, e.path
            elif n.endswith(IMAGE_EXTS):
                if ikey is None or n < ikey:
                    ikey, image = n, e.path
    return video, image


def _media_for_path(path):
    """フォルダなら中から、ファイルならそれ自体をメディアとして返す。"""
    if os.path.isfile(path):
        n = os.path.basename(path).lower()
        if n.endswith(VIDEO_EXTS):
            return path, None
        if n.endswith(IMAGE_EXTS):
            return None, path
        return None, None
    return _find_media(path)


def scan_folder(title, path, include_no_video=False):
    try:
        video, image = _media_for_path(path)
    except OSError:
        return None, True
    if video or include_no_video:
        return {
            "title": title,
            "image_path": image,
            "video_path": video,
            "folder_path": path,
            "no_video": not video,
        }, False
    return None, False


def _broken_item(title, reason, label, link=None, lnk_path=None):
    return {
        "title": title,
        "image_path": None,
        "video_path": None,
        "link": link,
        "broken": reason,
        "broken_label": label,
        "lnk_path": lnk_path,
    }


def scan_entry(title, path, is_lnk, include_no_video=False):
    if not is_lnk:
        return scan_folder(title, path, include_no_video)
    r = read_lnk(path)
    win = r.get("target") or (r.get("net_target") if ON_WINDOWS else None)
    if not win:
        net = r.get("net_target")
        reason = (
            "ネットワーク先のショートカットのため WSL から開けません"
            if net
            else r.get("error") or "リンク先パスを取り出せません"
        )
        return (
            _broken_item(
                title, reason, "ショートカットを\n読み取れません", net, path
            ),
            False,
        )
    last = None
    for target in _wsl_candidates(win):
        try:
            video, image = _media_for_path(target)
        except OSError as e:
            if last is None or not isinstance(e, FileNotFoundError):
                last = e
            continue
        item = (
            {
                "title": title,
                "image_path": image,
                "video_path": video,
                "link": target,
                "lnk_path": path,
                "folder_path": target if os.path.isdir(target) else None,
                "no_video": not video,
            }
            if video or include_no_video
            else None
        )
        return item, False
    if last is None or isinstance(last, FileNotFoundError):
        reason, label = "リンク先が見つかりません", "リンク先が\n見つかりません"
    else:
        hint = "（名前が長すぎる）" if last.errno == 36 else ""
        reason = f"リンク先を開けません: {last.strerror or last}{hint}"
        label = "リンク先を\n開けません"
    return _broken_item(title, reason, label, win, path), False


def scan_entry_safe(
    title, path, is_lnk, is_cancelled=None, include_no_video=False
):
    """想定外の例外でスキャン全体が止まらないよう、失敗は壊れカードとして返す。"""
    if is_cancelled and is_cancelled():
        return None, False
    try:
        return scan_entry(title, path, is_lnk, include_no_video)
    except Exception as e:
        return (
            _broken_item(
                title,
                f"読み取り中に内部エラー: {e}",
                "読み取りに\n失敗しました",
                None,
                path if is_lnk else None,
            ),
            False,
        )


class WorkerSignals(QObject):
    chunk = Signal(int, list)
    scanned = Signal(int, list, list)
    thumb = Signal(int, int, QImage)

    def __init__(self):
        super().__init__()
        self.gen = 0


class ScanTask(QRunnable):
    def __init__(self, sig, gen, root, include_no_video=False):
        super().__init__()
        self.sig, self.gen, self.root = sig, gen, root
        # v3.7: True のとき動画のないフォルダもカードとして返す。
        self.include_no_video = include_no_video

    def run(self):
        cancelled = lambda: self.gen != self.sig.gen
        failed, skipped, pending, entries = [], [], [], []
        try:
            with os.scandir(self.root) as it:
                for e in it:
                    if cancelled():
                        return
                    if e.name.startswith("."):
                        continue
                    if e.is_dir():
                        entries.append((e.name, e.path, False))
                    elif e.name.lower().endswith(".lnk"):
                        entries.append((e.name[:-4], e.path, True))
        except OSError:
            failed.append(self.root)
        entries.sort(key=lambda t: t[0].lower())

        if not entries:
            if not cancelled():
                self.sig.scanned.emit(self.gen, failed, skipped)
            return

        last = 0.0

        def handle(t, result):
            nonlocal pending, last
            item, err = result
            if item:
                pending.append(item)
            elif err:
                failed.append(t[0])
            else:
                skipped.append(t[0])
            now = time.monotonic()
            if pending and now - last >= CHUNK_INTERVAL:
                self.sig.chunk.emit(self.gen, pending)
                pending, last = [], now

        # 実測: ローカルディスクのフォルダだけなら逐次が最速
        # (2000件で逐次 0.09s / 4スレッド 0.30s / 16スレッド 0.46s)。
        # プールが効くのは wslpath 等の外部コマンドを呼ぶ .lnk が多い場合だけ。
        use_pool = len(entries) >= 50 and any(
            is_lnk for _, _, is_lnk in entries
        )
        if use_pool:
            ex = ThreadPoolExecutor(
                max(1, min(SCAN_WORKERS, len(entries)))
            )
            try:
                mapped = ex.map(
                    lambda t: scan_entry_safe(
                        *t, cancelled, self.include_no_video
                    ),
                    entries,
                )
                for t, result in zip(entries, mapped):
                    if cancelled():
                        return
                    handle(t, result)
            finally:
                ex.shutdown(wait=False, cancel_futures=True)
        else:
            for t in entries:
                if cancelled():
                    return
                handle(
                    t,
                    scan_entry_safe(
                        *t, cancelled, self.include_no_video
                    ),
                )
        if pending and not cancelled():
            self.sig.chunk.emit(self.gen, pending)
        if not cancelled():
            self.sig.scanned.emit(self.gen, failed, skipped)


class ThumbTask(QRunnable):
    def __init__(self, sig, gen, idx, path, w, h, dpr):
        super().__init__()
        self.sig, self.gen, self.idx, self.path = sig, gen, idx, path
        self.w, self.h, self.dpr = w, h, dpr

    def run(self):
        if self.gen != self.sig.gen:
            return
        img = QImage()
        reader = QImageReader(self.path)
        reader.setAutoTransform(True)  # EXIF Orientation を自動適用
        size = reader.size()
        if size.isValid() and not size.isEmpty():
            if size.width() > self.w or size.height() > self.h:
                reader.setScaledSize(
                    size.scaled(self.w, self.h, Qt.KeepAspectRatio)
                )
            img = reader.read()
        if not img.isNull():
            img.setDevicePixelRatio(self.dpr)
        if self.gen != self.sig.gen:
            return
        self.sig.thumb.emit(self.gen, self.idx, img)


class ClickableLabel(QLabel):
    clicked = Signal()
    double_clicked = Signal()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit()

    def contextMenuEvent(self, event):
        event.ignore()


class ElidedLabel(QLabel):
    def __init__(self, text=""):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.setMinimumWidth(50)
        self.set_full_text(text)

    def set_full_text(self, text):
        self._full = text
        self.setToolTip(text)
        self._elide()

    def _elide(self):
        if self.width() <= 1:
            self.setText(self._full)
            return
        elided = self.fontMetrics().elidedText(
            self._full, Qt.ElideMiddle, self.width()
        )
        self.setText(elided)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()


class ImagePopup(QWidget):
    BORDER = 3
    BORDER_COLOR = "#4DA3FF"
    DEFAULT_THUMB = (176, 116)

    def __init__(self, card_idx, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setFocusPolicy(Qt.StrongFocus)
        self.parent_win = parent
        self.card_idx = card_idx
        self._pixmap = QPixmap()
        self._last = None
        self._timer = QTimer(self, singleShot=True, interval=30)
        self._timer.timeout.connect(self._fit)

        min_w, min_h = self._min_size()
        self.init_w, self.init_h = min_w * 2, min_h * 2
        self.resize(self.init_w, self.init_h)
        p_rect = parent.rect()
        self.move(
            (p_rect.width() - self.init_w) // 2,
            (p_rect.height() - self.init_h) // 2,
        )

        layout = QVBoxLayout(self)
        b = self.BORDER
        layout.setContentsMargins(b, b, b, b)
        layout.setSpacing(6)

        self.img_label = ClickableLabel()
        self.img_label.setAlignment(Qt.AlignCenter)
        self.img_label.setCursor(Qt.PointingHandCursor)
        self.img_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.img_label.setMinimumSize(1, 1)
        self.img_label.clicked.connect(self.close)
        layout.addWidget(self.img_label, 1)

        # 下部コントロールバー（＜、再生、＞ボタン）
        nav = QHBoxLayout()
        nav.setContentsMargins(0, 0, 0, 0)
        # 間隔は 0 にする。左右ボタンが同じ幅で伸縮が等分なので、
        # 再生ボタンの中心が画面中央に来て、左右も中心から
        # 等距離・等間隔になる (spacing があると中心がずれる)。
        nav.setSpacing(0)
        self.btn_prev = self._make_btn("＜", "popup_btn", 64, lambda: self._go(-1))
        self.btn_play = self._make_btn("再生", "play", 88, self.play_video)
        self.btn_next = self._make_btn("＞", "popup_btn", 64, lambda: self._go(1))
        nav.addWidget(self.btn_prev)
        nav.addStretch()
        nav.addWidget(self.btn_play)
        nav.addStretch()
        nav.addWidget(self.btn_next)
        layout.addLayout(nav)

        # v3.7: 拡大画像の下部 (再生ボタンの上) に品番・タイトル・
        # 出演者を重ねる。
        # カードに戻らなくても、どの作品か分かるようにするため。
        # 色はカードと同じ (品番 #38BDF8 / タイトル #F8FAFC /
        # 出演者 #FACC15)。帯は半透明にして画像を隠しすぎない。
        # マウスイベントは透過するので、画像クリックで閉じる
        # 従来の挙動はそのまま使える。
        self._overlay_texts = ("", "", "", False)
        self._play_desired_w = 88
        self.info_overlay = QWidget(self)
        self.info_overlay.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.info_overlay.setStyleSheet(
            "background-color: rgba(15, 23, 42, 185);"
        )
        ov = QVBoxLayout(self.info_overlay)
        ov.setContentsMargins(12, 6, 12, 6)
        ov.setSpacing(1)
        self._ov_labels = []
        for color, size, bold in (
            ("#38BDF8", 15, True),   # 品番
            ("#F8FAFC", 14, False),  # タイトル
            ("#FACC15", 14, False),  # 出演者 (+ 緑のショートカット)
        ):
            lbl = QLabel()
            lbl.setAlignment(Qt.AlignCenter)
            lbl.setWordWrap(False)
            lbl.setTextFormat(Qt.RichText)
            weight = "bold" if bold else "normal"
            lbl.setStyleSheet(
                f"background: transparent; color: {color};"
                f" font-size: {size}px; font-weight: {weight};"
            )
            lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
            ov.addWidget(lbl)
            self._ov_labels.append(lbl)
        self.info_overlay.hide()

        self.update_content()

    @staticmethod
    def _make_btn(text, name, width, slot):
        btn = QPushButton(text)
        btn.setObjectName(name)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setFocusPolicy(Qt.NoFocus)
        btn.setFixedWidth(width)
        btn.clicked.connect(slot)
        return btn

    def _min_size(self):
        cards = self.parent_win.cards
        if cards:
            t = cards[0].thumb
            return t.width(), t.height()
        return self.DEFAULT_THUMB

    def _load_source(self, path):
        """拡大表示用の画像を読む。フル解像度で読み、_fit で一度だけ
        縮小する。二度がけ (読み込み時に縮小 + 表示時に縮小) は
        文字がにじむためやらない。4096px を超える巨大な画像だけ、
        読み込み時に 4096px までに抑える。"""
        if not path:
            return QPixmap()
        reader = QImageReader(path)
        reader.setAutoTransform(True)  # EXIF Orientation を自動適用
        size = reader.size()
        if size.isValid():
            longest = max(size.width(), size.height())
            if longest > 4096:
                reader.setScaledSize(size.scaled(4096, 4096, Qt.KeepAspectRatio))
        img = reader.read()
        return QPixmap() if img.isNull() else QPixmap.fromImage(img)

    def update_content(self):
        cards = self.parent_win.cards
        if not 0 <= self.card_idx < len(cards):
            return
        card = cards[self.card_idx]
        item = card.item

        self._pixmap = self._load_source(item.get("image_path"))
        if self._pixmap.isNull() and card.raw_pixmap is not None:
            self._pixmap = card.raw_pixmap

        self.btn_prev.setEnabled(self.card_idx > 0)
        self.btn_next.setEnabled(self.card_idx < len(cards) - 1)
        can_play = bool(item.get("video_path") and not item.get("broken"))
        self.btn_play.setEnabled(can_play)
        # v3.7: 動画なしカードの拡大では、再生ボタンの位置に
        # グレーで「動画がありません」と出す (無効表示のまま)。
        self.btn_play.setText(
            "動画がありません" if item.get("no_video") else "再生"
        )
        # 「動画がありません」は88pxでは切れるので、そのときだけ広げる。
        # 左右の伸縮が等分なので、中心は画面中央のまま動かない。
        self._play_desired_w = 140 if item.get("no_video") else 88
        self._layout_nav_buttons()

        # v3.7: 表示中のカードの品番・タイトル・出演者を帯へ渡す。
        # 前後移動 (_go) でもここを通るので、帯も一緒に切り替わる。
        self._overlay_texts = (
            card.model_no,
            card._title_text,
            card._performers,
            card._is_shortcut,
        )
        self._position_overlay()

        self._last = None
        if self._pixmap.isNull():
            if item.get("broken"):
                msg = "リンク切れ"
            elif item.get("no_video"):
                msg = "動画がありません。"
            elif not item.get("image_path"):
                msg = "画像なし"
            else:
                msg = "画像読み込みエラー"
            self.img_label.setText(msg)
        elif self.isVisible():
            self._fit()

    def _position_overlay(self):
        """v3.7: 情報帯を、実際に表示される画像の下部へ合わせる。

        画像は縦横比を保って中央に置かれるため、余白 (黒帯) ではなく
        画像そのものの矩形を計算して幅と左右を合わせ、帯の下端は
        画像表示域の下端 (再生ボタンのすぐ上) にそろえる。
        空の項目の行は出さない。長い行は帯の幅で省略する。
        """
        model, title, performers, is_shortcut = self._overlay_texts
        lines = [model, title, performers]
        if not any(lines) and not is_shortcut:
            self.info_overlay.hide()
            return

        area = self.img_label.geometry()
        if area.width() <= 1 or area.height() <= 1:
            return
        if self._pixmap.isNull():
            img_rect = QRect(area)
        else:
            size = self._pixmap.size().scaled(
                area.size(), Qt.KeepAspectRatio
            )
            img_rect = QRect(
                area.x() + (area.width() - size.width()) // 2,
                area.y() + (area.height() - size.height()) // 2,
                size.width(),
                size.height(),
            )

        width = max(1, img_rect.width())
        text_w = max(1, width - 24)  # 左右マージン 12px ずつ
        visible = 0
        for lbl, text in zip(self._ov_labels, lines):
            if not text and not (lbl is self._ov_labels[2] and is_shortcut):
                lbl.hide()
                continue
            fm = lbl.fontMetrics()
            if lbl is self._ov_labels[2] and is_shortcut:
                # カードと同じく、緑の「 ショートカット」の分を残す。
                sw = fm.horizontalAdvance(" ショートカット")
                shown = fm.elidedText(
                    text, Qt.ElideRight, max(0, text_w - sw)
                )
                rich = html.escape(shown)
                if shown:
                    rich += " "
                rich += (
                    '<span style="color:#4ADE80">ショートカット</span>'
                )
                lbl.setText(rich)
            else:
                lbl.setText(
                    html.escape(fm.elidedText(text, Qt.ElideRight, text_w))
                )
            lbl.show()
            visible += 1

        line_h = max(
            lbl.fontMetrics().height() for lbl in self._ov_labels
        )
        height = visible * (line_h + 1) + 11
        # 画像が帯より低い極端な場合でも、画像の下端より下へ出さない。
        height = min(height, img_rect.height())
        self.info_overlay.setGeometry(
            img_rect.x(),
            area.y() + area.height() - height,
            width,
            height,
        )
        self.info_overlay.raise_()
        self.info_overlay.show()

    def _go(self, delta):
        i = self.card_idx + delta
        if 0 <= i < len(self.parent_win.cards):
            self.card_idx = i
            self.update_content()

    def play_video(self):
        cards = self.parent_win.cards
        if 0 <= self.card_idx < len(cards):
            path = cards[self.card_idx].item.get("video_path")
            if path:
                self.parent_win.play_default(path)

    def _fit(self):
        if self._pixmap.isNull():
            return
        sz = self.img_label.size()
        target = (max(1, sz.width()), max(1, sz.height()))
        if target == self._last:
            return
        self._last = target
        dpr = self.devicePixelRatioF()
        pm = _scale_pixmap(
            self._pixmap,
            int(target[0] * dpr),
            int(target[1] * dpr),
        )
        pm.setDevicePixelRatio(dpr)
        self.img_label.setPixmap(pm)
        self._position_overlay()

    def wheelEvent(self, event):
        angle = event.angleDelta().y()
        if angle == 0:
            return
        factor = 1.1 if angle > 0 else 0.9
        curr_w, curr_h = self.width(), self.height()
        min_w, min_h = self._min_size()
        parent_rect = self.parent_win.rect()
        max_w = max(min_w, parent_rect.width() - 50)
        max_h = max(min_h, parent_rect.height() - 50)

        f = min(factor, max_w / curr_w, max_h / curr_h)
        f = max(f, min_w / curr_w, min_h / curr_h)
        if abs(f - 1.0) < 1e-4:
            return
        new_w, new_h = round(curr_w * f), round(curr_h * f)
        c = self.geometry().center()
        # 親ウィンドウの領域外へはみ出さないよう位置をクランプ
        new_x = max(0, min(c.x() - new_w // 2, parent_rect.width() - new_w))
        new_y = max(0, min(c.y() - new_h // 2, parent_rect.height() - new_h))
        self.setGeometry(new_x, new_y, new_w, new_h)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#000000"))
        b = self.BORDER
        pen = QPen(QColor(self.BORDER_COLOR))
        pen.setWidth(b)
        p.setPen(pen)
        p.drawRect(QRect(b // 2, b // 2, self.width() - b, self.height() - b))
        p.end()

    def showEvent(self, event):
        super().showEvent(event)
        self.setFocus()
        self._timer.start()

    def _layout_nav_buttons(self):
        """下部ボタンの幅を窓幅に合わせ、最小化でも重ならないようにする。

        通常は左右64px・再生88px (動画なしは140px)。窓が狭いときは
        まず左右を、次に再生ボタンを縮める。左右同幅・伸縮等分なので
        再生ボタンの中心は画面中央のまま。
        """
        avail = max(0, self.width() - self.BORDER * 2)
        play_w = self._play_desired_w
        side_w = 64
        if side_w * 2 + play_w > avail:
            side_w = max(36, (avail - play_w) // 2)
        if side_w * 2 + play_w > avail:
            play_w = max(60, avail - side_w * 2)
        self.btn_prev.setFixedWidth(side_w)
        self.btn_next.setFixedWidth(side_w)
        self.btn_play.setFixedWidth(play_w)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_nav_buttons()
        self._timer.start()
        # レイアウト確定後の画像領域で帯を置き直す (30ms 後の _fit でも
        # 置き直すので、ここは即時追随のためのもの)。
        self._position_overlay()

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key_Escape:
            self.close()
        elif key in (Qt.Key_Left, Qt.Key_Up):
            self._go(-1)
        elif key in (Qt.Key_Right, Qt.Key_Down):
            self._go(1)
        else:
            super().keyPressEvent(event)


class VideoCardWidget(QWidget):
    play_clicked = Signal(str)
    thumb_clicked = Signal(int)
    context_requested = Signal(object, QPoint)
    folder_open_requested = Signal(str)

    def __init__(self, item, card_w, dpr, index):
        super().__init__()
        self.setObjectName("card")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.index = index
        tip = html.escape(item["title"])
        broken = item.get("broken")
        if broken:
            self.setProperty("broken", True)
            tip += f"<br>⚠ {html.escape(broken)}"
        if item.get("no_video"):
            # v3.7: 動画なしカードはピンク枠 (スタイル側) で区別する。
            self.setProperty("no_video", True)
            tip += "<br>動画がありません。"
            if not item.get("image_path") and item.get("folder_path"):
                tip += "<br>ダブルクリックでこのフォルダへ移動"
        if item.get("link"):
            prefix = "保存されているリンク先: " if broken else "→ "
            tip += f"<br>🔗 {prefix}{html.escape(item['link'])}"
        self._tip = f"<p>{tip}</p>"
        self.setToolTip(self._tip)
        self.item = item
        self.raw_pixmap = None
        self.thumb_req_w = 0
        self._elide_key = None
        self._dpr = dpr
        self._card_w = 0

        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.setSpacing(4)
        lay.setSizeConstraint(QVBoxLayout.SetFixedSize)

        # v3.6: リンクのときだけ、名前の末尾の「 - ショートカット」
        # (区切りなしの「ショートカット」も) を取り除いてから分ける。
        # 取り除かないと、括弧の後ろに文字があることになって
        # 出演者が抽出できない。取り除いた印は出演者の後ろに緑で出す。
        title_src = item["title"]
        self._is_shortcut = False
        if item.get("link") or item.get("lnk_path"):
            title_src, self._is_shortcut = strip_shortcut_suffix(title_src)
        self.model_no, title_text, performers = parse_folder_name(title_src)

        lbl = QLabel(self.model_no)
        lbl.setObjectName("model")
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setFixedHeight(18)
        lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(lbl)

        self._title_text = title_text
        self._performers = performers
        self.title_lbl = QLabel()
        self.title_lbl.setObjectName("title")
        self.title_lbl.setAlignment(Qt.AlignCenter)
        self.title_lbl.setWordWrap(False)
        self.title_lbl.setTextFormat(Qt.RichText)
        self.title_lbl.setFixedHeight(TITLE_H)
        self.title_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.title_lbl.setAttribute(Qt.WA_TransparentForMouseEvents)
        lay.addWidget(self.title_lbl)

        if broken:
            self.thumb = ClickableLabel("⚠\n" + item["broken_label"])
            self.thumb.setObjectName("thumb_broken")
            self.thumb.setWordWrap(True)
        elif item.get("no_video") and not item.get("image_path"):
            # 画像もないときだけサムネイル欄にメッセージを出す。
            # ジャケット画像がある場合は通常どおり表示し、
            # 「動画がありません」は再生ボタンの位置に出す。
            self.thumb = ClickableLabel("動画がありません。")
            self.thumb.setObjectName("thumb_no_video")
            self.thumb.setWordWrap(True)
        else:
            msg = "読込中..." if item["image_path"] else "画像なし"
            self.thumb = ClickableLabel(msg)
            self.thumb.setObjectName("thumb")
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setToolTip(self._tip)
        self.thumb.clicked.connect(self._on_thumb_click)
        self.thumb.double_clicked.connect(self._open_folder_if_empty)
        if self._is_empty_folder():
            self.thumb.setCursor(Qt.PointingHandCursor)
        lay.addWidget(self.thumb)

        self.btn_play = QPushButton("再生")
        self.btn_play.setObjectName("play")
        self.btn_play.setToolTip(self._tip)
        if broken:
            self.btn_play.setText("リンク切れ")
            self.btn_play.setEnabled(False)
        elif item.get("no_video"):
            self.btn_play.setText("動画がありません")
            self.btn_play.setEnabled(False)
        else:
            self.btn_play.setCursor(Qt.PointingHandCursor)
            self.btn_play.clicked.connect(self._on_play)
        lay.addWidget(self.btn_play)

        self.apply_size(card_w)

    def apply_size(self, card_w):
        if card_w == self._card_w:
            return
        self._card_w = card_w
        self.setFixedWidth(card_w)
        w = card_w - 12
        h = int(w * 0.66)
        self.thumb.setFixedSize(w, h)
        self._elide_title()
        self._show_raw()

    def _show_raw(self):
        if self.raw_pixmap is None:
            return
        d = self._dpr
        pm = self.raw_pixmap.scaled(
            int(self.thumb.width() * d),
            int(self.thumb.height() * d),
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
        pm.setDevicePixelRatio(d)
        self.thumb.setPixmap(pm)

    def _elide_title(self):
        """タイトルと出演者をそれぞれ1行に収まるよう省略する。

        v3.2: カードのタイトル表示は3行 (品番ラベル + タイトル + 出演者)。
        タイトルは白色、出演者は黄色で、長い場合は各行を「…」で切る。
        v3.6: リンクのカードは出演者の後ろに緑の「ショートカット」を出す。
        1行ごとの省略には QFontMetrics.elidedText を使う
        (旧版の boundingRect による二分探索は不要になった)。
        同じ (幅, タイトル, 出演者, ショートカットか) ならキャッシュして即 return する。
        """
        w = self.thumb.width()
        if w <= 0:
            return
        key = (w, self._title_text, self._performers, self._is_shortcut)
        if self._elide_key == key:
            return
        fm = self.title_lbl.fontMetrics()
        title = fm.elidedText(self._title_text, Qt.ElideRight, w)
        if self._performers or self._is_shortcut:
            if self._performers:
                if self._is_shortcut:
                    # 緑の「 ショートカット」の分を残して出演者を切る。
                    sw = fm.horizontalAdvance(" ショートカット")
                    perf = fm.elidedText(
                        self._performers, Qt.ElideRight, max(0, w - sw)
                    )
                else:
                    perf = fm.elidedText(self._performers, Qt.ElideRight, w)
                line2 = (
                    f'<span style="color:#FACC15">{html.escape(perf)}</span>'
                )
                if self._is_shortcut:
                    line2 += (
                        '<span style="color:#4ADE80"> ショートカット</span>'
                    )
            else:
                line2 = '<span style="color:#4ADE80">ショートカット</span>'
            text = f"{html.escape(title)}<br>{line2}"
        else:
            text = html.escape(title)
        self.title_lbl.setText(text)
        self._elide_key = key

    def showEvent(self, event):
        super().showEvent(event)
        self._elide_title()

    def set_image(self, pixmap):
        old = self.raw_pixmap
        if (
            old is not None
            and pixmap.width() * pixmap.height() < old.width() * old.height()
        ):
            return
        self.raw_pixmap = pixmap
        self._show_raw()
        self.thumb.setCursor(Qt.PointingHandCursor)

    def set_image_error(self):
        if self.raw_pixmap is None:
            self.thumb.setText("画像エラー")

    def contextMenuEvent(self, event):
        self.context_requested.emit(self, event.globalPos())

    def _is_empty_folder(self):
        # v3.7: 動画もジャケット画像もないフォルダだけ、
        # ダブルクリックで中へ移動できる。
        return bool(
            self.item.get("no_video")
            and not self.item.get("image_path")
            and not self.item.get("broken")
            and self.item.get("folder_path")
        )

    def _open_folder_if_empty(self):
        if self._is_empty_folder():
            self.folder_open_requested.emit(self.item["folder_path"])

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton and self._is_empty_folder():
            self._open_folder_if_empty()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def _on_thumb_click(self):
        if self.item.get("image_path") and not self.item.get("broken"):
            self.thumb_clicked.emit(self.index)

    def _on_play(self):
        self.btn_play.setEnabled(False)
        self.btn_play.setText("起動中...")
        self.play_clicked.emit(self.item["video_path"])
        if not hasattr(self, "_play_timer"):
            self._play_timer = QTimer(self)
            self._play_timer.setSingleShot(True)
            self._play_timer.timeout.connect(self._reset_play)
        self._play_timer.start(1500)

    def _reset_play(self):
        try:
            self.btn_play.setEnabled(True)
            self.btn_play.setText("再生")
        except RuntimeError:
            pass


class FolderNameEditDialog(QDialog):
    """v3.7: 品番・タイトル・出演者を入力してフォルダ名を編集する。

    組み立てた名前をその場で見せ、使えない文字はエラー (変更不可)、
    命名ルールに合わない点は警告として表示する。
    括弧は半角 ()、区切りは半角スペースにそろえる。
    """

    def __init__(self, model, title, performers, note="", parent=None):
        super().__init__(parent)
        self.setWindowTitle("フォルダ名の編集")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.setSpacing(8)

        self.edits = {}
        for key, label, value in (
            ("model", "品番", model),
            ("title", "タイトル", title),
            ("performers", "出演者", performers),
        ):
            row = QHBoxLayout()
            lbl = QLabel(label)
            lbl.setFixedWidth(64)
            edit = QLineEdit(value)
            edit.textChanged.connect(self._refresh)
            row.addWidget(lbl)
            row.addWidget(edit, 1)
            lay.addLayout(row)
            self.edits[key] = edit

        self.lbl_preview = QLabel()
        self.lbl_preview.setWordWrap(True)
        lay.addWidget(self.lbl_preview)
        self.lbl_message = QLabel()
        self.lbl_message.setWordWrap(True)
        lay.addWidget(self.lbl_message)
        if note:
            lbl_note = QLabel(note)
            lbl_note.setWordWrap(True)
            lbl_note.setStyleSheet("color: #94A3B8; font-size: 11px;")
            lay.addWidget(lbl_note)

        buttons = QHBoxLayout()
        buttons.addStretch()
        self.btn_change = QPushButton("変更")
        self.btn_change.setObjectName("play")
        self.btn_change.setCursor(Qt.PointingHandCursor)
        self.btn_change.clicked.connect(self.accept)
        btn_cancel = QPushButton("キャンセル")
        btn_cancel.setCursor(Qt.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)
        buttons.addWidget(self.btn_change)
        buttons.addWidget(btn_cancel)
        lay.addLayout(buttons)
        self._refresh()
        self.edits["title"].setFocus()

    def values(self):
        return tuple(
            self.edits[k].text() for k in ("model", "title", "performers")
        )

    def built_name(self):
        return build_folder_name(*self.values())

    def warnings(self):
        return validate_folder_name(*self.values())[1]

    def _refresh(self):
        errors, warnings = validate_folder_name(*self.values())
        self.lbl_preview.setText(f"新しい名前: {self.built_name()}")
        if errors:
            self.lbl_message.setText("\n".join(errors))
            self.lbl_message.setStyleSheet("color: #F87171;")
        elif warnings:
            self.lbl_message.setText(
                "⚠ " + "\n⚠ ".join(warnings)
            )
            self.lbl_message.setStyleSheet("color: #FACC15;")
        else:
            self.lbl_message.setText("")
        self.btn_change.setEnabled(not errors)


class MiniBrowserApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Silkey")
        self.setWindowIcon(QIcon(resource_path("Silkey.ico")))

        screen = QApplication.primaryScreen()
        if screen is not None:
            screen_geom = screen.availableGeometry()
            self.max_w, self.max_h = screen_geom.width(), screen_geom.height()
        else:
            self.max_w, self.max_h = 1280, 800
        self.min_w, self.min_h = self.max_w // 2, self.max_h // 2
        self.setMinimumSize(self.min_w, self.min_h)
        # アプリ名を固定しておく (空のときだけだと、実行方法で
        # QSettings のファイル名が Silkey_optimized_v3.py.conf 等に変わるため)。
        QCoreApplication.setOrganizationName("Silkey")
        QCoreApplication.setApplicationName("Silkey")
        self._settings = QSettings()
        _geo = self._settings.value("geometry")
        if _geo:
            self.restoreGeometry(_geo)
        else:
            self.resize(int(self.max_w * 0.75), int(self.max_h * 0.75))

        self.setStyleSheet(STYLE)

        _last = self._settings.value("last_dir")
        self.parent_dir = (
            _last if _last and os.path.isdir(_last) else os.getcwd()
        )
        self.items = []
        self.cards = []
        # v3.7: 動画のないフォルダもカード表示するか (最上段トグル)。
        # 設定には保存しない (起動時は動画のあるフォルダだけ)。
        self.show_no_video = False
        self.render_index = 0
        self.saved_tree_width = 190
        self._popup = None

        style = self.style()
        self.icon_closed = style.standardIcon(QStyle.SP_DirClosedIcon)
        self.icon_open = style.standardIcon(QStyle.SP_DirOpenIcon)

        self.signals = WorkerSignals()
        self.signals.chunk.connect(self._on_chunk)
        self.signals.scanned.connect(self._on_scanned)
        self.signals.thumb.connect(self._on_thumb)
        self.thumb_pool = QThreadPool(self)
        self.thumb_pool.setMaxThreadCount(min(8, os.cpu_count() or 4))
        # v3.4: デコード済みサムネイルのセッション内キャッシュ。
        # 再読み込みやスクロール戻りで同じ画像を再デコードしないための
        # もの。キーは (画像パス, ファイルサイズ, 更新時刻, 要求幅)。
        # 画像が差し替わるとサイズか更新時刻が変わるので、古い絵が
        # 残ることはない。200件まで (古いものから捨てる)。
        self._thumb_cache = OrderedDict()
        self._thumb_cache_max = 200

        self._resize_timer = QTimer(self, singleShot=True, interval=80)
        self._resize_timer.timeout.connect(self.perform_delayed_resize)
        self._batch_timer = QTimer(self, singleShot=True, interval=0)
        self._batch_timer.timeout.connect(self.render_next_batch)
        self._scroll_timer = QTimer(self, singleShot=True, interval=30)
        self._scroll_timer.timeout.connect(self._request_visible)
        # v3.1: 再読み込み時の表示位置の復元用。形式は
        # (世代, アンカーの識別子, アンカーの番号, 行内でのずれpx)。
        self._scroll_anchor = None
        # v3.3: 復元の再試行で最後に見た最大値。レイアウトの確定待ちで
        # 最大値が伸びている間だけ再試行するための目安。
        self._scroll_anchor_last_max = -1
        # v3.1: スキャン完了済みの世代。アンカーの項目が消えた場合の
        # 代替位置への復元は、スキャン完了後だけ行う。
        self._scan_done_gen = -1

        self._build_gui()
        self._update_parent_button()
        _split = self._settings.value("splitter")
        if _split:
            self.splitter.restoreState(_split)
        QTimer.singleShot(0, self.load_items)

    def _build_gui(self):
        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        main = QVBoxLayout(central)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)

        top = QWidget()
        top.setObjectName("topbar")
        top.setFixedHeight(45)
        bar = QHBoxLayout(top)
        bar.setContentsMargins(10, 4, 10, 4)

        self.btn_toggle_tree = QPushButton(" ◀ フォルダ非表示")
        self.btn_toggle_tree.setObjectName("toggle")
        self.btn_toggle_tree.setIcon(self.icon_open)
        self.btn_toggle_tree.setIconSize(QSize(18, 18))
        self.btn_toggle_tree.setCursor(Qt.PointingHandCursor)
        self.btn_toggle_tree.clicked.connect(self.toggle_tree)
        bar.addWidget(self.btn_toggle_tree)
        bar.addSpacing(6)

        self.btn_reload = QPushButton()
        self.btn_reload.setObjectName("reload")
        self.btn_reload.setIcon(make_reload_icon(18, self.devicePixelRatioF()))
        self.btn_reload.setIconSize(QSize(18, 18))
        self.btn_reload.setToolTip("同じフォルダとフォルダツリーを再読み込み")
        self.btn_reload.setCursor(Qt.PointingHandCursor)
        self.btn_reload.clicked.connect(self.on_reload_clicked)
        bar.addWidget(self.btn_reload)
        bar.addSpacing(6)

        self.btn_no_video = QPushButton("動画なしも表示")
        self.btn_no_video.setObjectName("toggle_cards")
        self.btn_no_video.setCheckable(True)
        self.btn_no_video.setToolTip(
            "動画の入っていないフォルダも、ピンク枠のカードで表示します"
        )
        self.btn_no_video.setCursor(Qt.PointingHandCursor)
        self.btn_no_video.clicked.connect(self.on_toggle_no_video)
        bar.addWidget(self.btn_no_video)
        bar.addSpacing(6)

        self.btn_parent = QPushButton("↑ 親フォルダ")
        self.btn_parent.setObjectName("toggle")
        self.btn_parent.setToolTip("親フォルダへ移動")
        self.btn_parent.setCursor(Qt.PointingHandCursor)
        self.btn_parent.clicked.connect(self.on_parent_clicked)
        bar.addWidget(self.btn_parent)
        bar.addSpacing(10)

        tag = QLabel("選択パス:")
        tag.setObjectName("tag")
        bar.addWidget(tag)
        self.lbl_path = ElidedLabel(self.parent_dir)
        self.lbl_path.setObjectName("path")
        bar.addWidget(self.lbl_path, 1)

        self.lbl_status = QLabel("")
        self.lbl_status.setObjectName("status")
        bar.addWidget(self.lbl_status)
        bar.addSpacing(10)

        btn_exit = QPushButton("終了")
        btn_exit.setObjectName("exit")
        btn_exit.setCursor(Qt.PointingHandCursor)
        btn_exit.clicked.connect(self.close)
        bar.addWidget(btn_exit)
        main.addWidget(top)

        self.splitter = QSplitter(Qt.Horizontal)
        self.file_model = self._create_file_model()

        self.tree_view = QTreeView()
        self.tree_view.setModel(self.file_model)
        self._configure_tree_view()
        self.tree_view.clicked.connect(self.on_tree_item_clicked)
        self.splitter.addWidget(self.tree_view)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        sb = self.scroll_area.verticalScrollBar()
        sb.valueChanged.connect(lambda *_: self._scroll_timer.start())
        self._reset_grid()
        self.splitter.addWidget(self.scroll_area)

        self.splitter.setSizes([190, 1160])
        self.splitter.splitterMoved.connect(self._on_splitter_moved)
        main.addWidget(self.splitter)

    def _reset_grid(self):
        self.grid_container = QWidget()
        self.grid_container.setObjectName("grid")
        self.grid_layout = QGridLayout(self.grid_container)
        self.grid_layout.setSpacing(GRID_SPACING)
        self.grid_layout.setContentsMargins(
            GRID_MARGIN, GRID_MARGIN, GRID_MARGIN, GRID_MARGIN
        )
        self.grid_layout.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.lbl_empty = QLabel("読み込み中…")
        self.lbl_empty.setObjectName("empty")
        self.grid_layout.addWidget(self.lbl_empty, 0, 0, 1, COLUMNS)
        self.scroll_area.setWidget(self.grid_container)

    def _set_tree_toggle_ui(self, shown):
        self.btn_toggle_tree.setIcon(
            self.icon_open if shown else self.icon_closed
        )
        self.btn_toggle_tree.setText(
            " ◀ フォルダ非表示" if shown else " ▶ フォルダ表示"
        )

    def toggle_tree(self):
        left, right = self.splitter.sizes()
        shown = left > 20
        if shown:
            self.saved_tree_width = left
            self.splitter.setSizes([0, left + right])
        else:
            w = max(150, self.saved_tree_width)
            self.splitter.setSizes([w, max(100, right - w)])
        self._set_tree_toggle_ui(not shown)
        self.schedule_resize()

    def _on_splitter_moved(self, *_):
        left = self.splitter.sizes()[0]
        if left > 20:
            self.saved_tree_width = left
        self._set_tree_toggle_ui(left > 20)
        self.schedule_resize()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.schedule_resize()

    def schedule_resize(self):
        self._resize_timer.start()

    def _card_width(self):
        w = self.scroll_area.viewport().width()
        return max(MIN_CARD_W, (w - 50) // COLUMNS) if w > 100 else 200

    def perform_delayed_resize(self):
        if self.scroll_area.viewport().width() <= 100:
            return
        card_w = self._card_width()
        self.grid_container.setUpdatesEnabled(False)
        for card in self.cards:
            card.apply_size(card_w)
        self.grid_container.setUpdatesEnabled(True)
        self._request_visible()

    def _create_file_model(self):
        model = QFileSystemModel()
        model.setFilter(QDir.AllDirs | QDir.NoDotAndDotDot)
        model.setOption(QFileSystemModel.DontWatchForChanges, True)
        model.setOption(QFileSystemModel.DontUseCustomDirectoryIcons, True)
        model.setRootPath("")
        return model

    def _configure_tree_view(self):
        for i in range(1, self.file_model.columnCount()):
            self.tree_view.setColumnHidden(i, True)
        self.tree_view.setIndentation(12)
        self.tree_view.setUniformRowHeights(True)
        idx = self.file_model.index(self.parent_dir)
        if idx.isValid():
            self.tree_view.setCurrentIndex(idx)
            self.tree_view.scrollTo(idx)

    def reload_tree(self):
        old_model = self.file_model
        self.file_model = self._create_file_model()
        self.tree_view.setModel(self.file_model)
        self._configure_tree_view()
        old_model.deleteLater()

    @staticmethod
    def _anchor_key(item):
        # 項目の識別子。壊れたリンクは video_path がないので lnk_path、
        # それもなければタイトルで代用する。
        return (
            item.get("video_path")
            or item.get("lnk_path")
            or item.get("folder_path")
            or item.get("title")
        )

    @staticmethod
    def _thumb_cache_key(path, w):
        # サムネイルキャッシュのキー。画像が差し替わればサイズか
        # 更新時刻が変わるので、古い絵が残ることはない。
        try:
            st = os.stat(path)
        except OSError:
            return None
        return (path, st.st_size, st.st_mtime_ns, w)

    def _capture_scroll_anchor(self):
        """再読み込み前の表示位置を覚える。

        一番上に見えている行の先頭カードを識別子で覚え、行内での
        ピクセルずれも一緒に残す。フォルダの増減で並びがずれても、
        同じカードの位置に戻れる。カードがなければ None。
        """
        if not self.cards:
            return None
        row_h = self._row_height()
        if row_h <= 0:
            return None
        sb = self.scroll_area.verticalScrollBar()
        top = sb.value()
        row = max(0, (top - GRID_MARGIN) // row_h)
        idx = min(row * COLUMNS, len(self.cards) - 1)
        dy = top - (GRID_MARGIN + row * row_h)
        return (self._anchor_key(self.cards[idx].item), idx, dy)

    def _restore_scroll_anchor(self):
        """描画済みの範囲にアンカーが現れたら、スクロール位置を戻す。

        再読み込みではグリッドを作り直すためスクロールバーが0に戻る。
        アンカーのカードが描画された時点で、その行の位置まで戻す。
        描画は上から順に進むので、アンカーより上の行はもう動かない
        (カードの高さは幅で決まり、サムネイル読み込みでは変わらない)。
        途中で描画が増えて最大値が伸び、求める位置に届かないうちは
        保留して次のバッチでやり直す。アンカーの項目が消えていた
        場合は、スキャン完了後に同じ番号の位置に戻す。
        描画もスキャンも終わった後でも、レイアウトの確定が遅れて
        最大値が小さく見えていることがある。その場合は最大値が
        伸びる間だけやり直し、伸びなくなったら最大値で止める。
        """
        anchor = self._scroll_anchor
        if anchor is None or not self.cards:
            return
        gen, key, idx, dy = anchor
        if gen != self.signals.gen:
            self._scroll_anchor = None
            return
        if not self.items:
            return
        row_h = self._row_height()
        if row_h <= 0:
            return
        target_idx = None
        for i, item in enumerate(self.items):
            if self._anchor_key(item) == key:
                target_idx = i
                break
        scan_done = gen == self._scan_done_gen
        all_rendered = self.render_index >= len(self.items)
        if target_idx is None:
            # まだスキャン中なら後のチャンクで現れるかもしれないので待つ。
            if not scan_done or not all_rendered:
                return
            target_idx = min(idx, len(self.items) - 1)
        if target_idx >= self.render_index:
            # アンカーのカードがまだ描画されていないので待つ。
            return
        row = target_idx // COLUMNS
        sb = self.scroll_area.verticalScrollBar()
        value = GRID_MARGIN + row * row_h + dy
        sb.setValue(max(0, min(value, sb.maximum())))
        if value <= sb.maximum():
            # 求める位置に届いたので完了。
            self._scroll_anchor = None
            return
        if not (scan_done and all_rendered):
            # まだ描画・スキャン途中なので保留し、次のバッチでやり直す。
            return
        # スキャンも描画も終わっているのに求める位置に届かない。
        # バッチ描画ではレイアウトの確定が遅れ、スクロールバーの
        # 最大値が小さく見えていることがある (一番下までスクロール
        # していた場合に、手前の位置で止まってしまう原因)。
        # 最大値が伸びている間は、イベントループが回ってレイアウトが
        # 確定するのを待ってやり直す。最大値が変わらなくなったら
        # 本当に届かない位置として最大値に止めて完了する。
        if sb.maximum() > self._scroll_anchor_last_max:
            self._scroll_anchor_last_max = sb.maximum()
            QTimer.singleShot(0, self._restore_scroll_anchor)
        else:
            self._scroll_anchor = None

    def on_reload_clicked(self):
        anchor = self._capture_scroll_anchor()
        self.reload_tree()
        self.load_items()
        self._scroll_anchor_last_max = -1
        if anchor is not None:
            key, idx, dy = anchor
            self._scroll_anchor = (self.signals.gen, key, idx, dy)
        else:
            self._scroll_anchor = None

    def navigate_to(self, path):
        if not path or not os.path.isdir(path):
            return
        self.parent_dir = path
        self.lbl_path.set_full_text(path)
        self._update_parent_button()
        idx = self.file_model.index(path)
        if idx.isValid():
            self.tree_view.setCurrentIndex(idx)
            self.tree_view.scrollTo(idx)
        self.load_items()

    def _update_parent_button(self):
        parent = os.path.dirname(os.path.abspath(self.parent_dir))
        self.btn_parent.setEnabled(
            os.path.abspath(self.parent_dir) != parent
        )

    def on_parent_clicked(self):
        parent = os.path.dirname(os.path.abspath(self.parent_dir))
        if parent != os.path.abspath(self.parent_dir):
            self.navigate_to(parent)

    def on_tree_item_clicked(self, index):
        path = self.file_model.filePath(index)
        if path:
            self.navigate_to(path)

    def load_items(self):
        self.signals.gen += 1
        self._batch_timer.stop()
        self.thumb_pool.clear()
        popup, self._popup = self._popup, None
        if popup is not None:
            popup.close()
        self.items = []
        self.cards = []
        self.render_index = 0
        self.lbl_status.setText("読み込み中…")
        self._reset_grid()
        task = ScanTask(
            self.signals,
            self.signals.gen,
            self.parent_dir,
            self.show_no_video,
        )
        QThreadPool.globalInstance().start(task)

    def _on_chunk(self, gen, items):
        if gen != self.signals.gen:
            return
        if not self.items:
            self.grid_layout.removeWidget(self.lbl_empty)
            self.lbl_empty.deleteLater()
        self.items.extend(items)
        self.lbl_status.setText(f"読み込み中… {len(self.items)}件")
        if not self._batch_timer.isActive():
            self._batch_timer.start()

    def _on_scanned(self, gen, failed, skipped):
        if gen != self.signals.gen:
            return
        self._scan_done_gen = gen
        nb = sum(1 for i in self.items if i.get("broken"))
        nv = sum(1 for i in self.items if i.get("no_video"))
        status = f"{len(self.items) - nb - nv}件"
        if nv:
            status += f"  動画なし {nv}"
        if nb:
            status += f"  ⚠ 追えないリンク {nb}"
        if failed:
            status += f"  ⚠ 読取失敗 {len(failed)}"
        if skipped:
            status += f"  動画なし {len(skipped)}"
        self.lbl_status.setText(status)
        if not self.items:
            self.lbl_empty.setText(
                "フォルダが見つかりません"
                if self.show_no_video
                else "動画が見つかりません"
            )
        # 描画がスキャンより先に終わっていた場合の、復元の最後の機会。
        self._restore_scroll_anchor()

    def render_next_batch(self):
        card_w = self._card_width()
        dpr = self.devicePixelRatioF()
        start = self.render_index
        end = min(start + BATCH_SIZE, len(self.items))

        self.grid_container.setUpdatesEnabled(False)
        for i in range(start, end):
            card = VideoCardWidget(self.items[i], card_w, dpr, i)
            card.play_clicked.connect(self.play_default)
            card.thumb_clicked.connect(self.show_image_popup)
            card.context_requested.connect(self.show_card_menu)
            card.folder_open_requested.connect(self.navigate_to)
            self.cards.append(card)
            self.grid_layout.addWidget(card, *divmod(i, COLUMNS))
        self.grid_container.setUpdatesEnabled(True)

        self.render_index = end
        self._request_visible()
        self._restore_scroll_anchor()
        if end < len(self.items):
            self._batch_timer.start()

    def _row_height(self):
        card = self.cards[0]
        h = card.height() or card.sizeHint().height()
        if h <= 0:
            h = int((self._card_width() - 12) * 0.66) + 18 + TITLE_H + 30 + 20
        return h + GRID_SPACING

    def _request_visible(self):
        if not self.cards:
            return
        dpr = self.devicePixelRatioF()
        top = self.scroll_area.verticalScrollBar().value()
        vh = self.scroll_area.viewport().height()
        row_h = self._row_height()

        def row(y):
            return max(0, (y - GRID_MARGIN) // row_h)

        vis_first, vis_last = row(top), row(top + vh)
        lo, hi = row(top - vh), row(top + 2 * vh)
        gen = self.signals.gen
        # 画面内の行を先に要求し、次に前後のバッファ行を要求する。
        # バッファ分を先に入れると、画面内のサムネイル表示が
        # デコード待ちの後ろに回ってしまうため。
        lo_i = lo * COLUMNS
        hi_i = min((hi + 1) * COLUMNS, len(self.cards))
        vis_i0 = vis_first * COLUMNS
        vis_i1 = min((vis_last + 1) * COLUMNS, len(self.cards))
        order = (
            list(range(vis_i0, vis_i1))
            + list(range(lo_i, vis_i0))
            + list(range(vis_i1, hi_i))
        )
        for i in order:
            card = self.cards[i]
            path = card.item["image_path"]
            if not path:
                continue
            w = int(card.thumb.width() * dpr)
            if card.thumb_req_w and w <= card.thumb_req_w * 1.15:
                continue
            # セッション内キャッシュにあればデコードしない。
            key = self._thumb_cache_key(path, w)
            if key is not None and key in self._thumb_cache:
                self._thumb_cache.move_to_end(key)
                card.thumb_req_w = w
                card.set_image(QPixmap.fromImage(self._thumb_cache[key]))
                continue
            card.thumb_req_w = w
            h = int(card.thumb.height() * dpr)
            task = ThumbTask(self.signals, gen, i, path, w, h, dpr)
            prio = 1 if vis_first <= i // COLUMNS <= vis_last else 0
            self.thumb_pool.start(task, prio)

    def _on_thumb(self, gen, idx, image):
        if gen != self.signals.gen or idx >= len(self.cards):
            return
        if image.isNull():
            # 修正前: thumb_req_w が要求済みのまま残り、スクロールで戻って
            # も再要求されず「画像エラー」のままになっていた。
            self.cards[idx].thumb_req_w = 0
            self.cards[idx].set_image_error()
        else:
            card = self.cards[idx]
            card.set_image(QPixmap.fromImage(image))
            # デコード済みをセッション内キャッシュに残す。
            key = self._thumb_cache_key(card.item["image_path"], card.thumb_req_w)
            if key is not None:
                self._thumb_cache[key] = image
                while len(self._thumb_cache) > self._thumb_cache_max:
                    self._thumb_cache.popitem(last=False)

    def show_image_popup(self, card_idx):
        if self._popup is not None:
            self._popup.card_idx = card_idx
            self._popup.update_content()
            self._popup.raise_()
            return
        popup = ImagePopup(card_idx, self)
        popup.destroyed.connect(lambda *_: self._on_popup_destroyed(popup))
        self._popup = popup
        popup.show()

    def _on_popup_destroyed(self, popup):
        if self._popup is popup:
            self._popup = None

    def on_toggle_no_video(self, checked):
        # v3.7: 動画なしフォルダのカード表示を切り替える。
        # 表示位置はできるだけ保ったまま読み直す。
        self.show_no_video = bool(checked)
        anchor = self._capture_scroll_anchor()
        self.load_items()
        self._scroll_anchor_last_max = -1
        if anchor is not None:
            key, idx, dy = anchor
            self._scroll_anchor = (self.signals.gen, key, idx, dy)
        else:
            self._scroll_anchor = None

    def show_card_menu(self, card, pos):
        menu = QMenu(self)
        clip = QApplication.clipboard()
        entries = [
            ("フォルダ名を編集", lambda: self.edit_folder_name(card)),
            ("品番をコピー", lambda: clip.setText(card.model_no)),
        ]
        if card.item.get("broken"):
            if card.item.get("lnk_path"):
                entries.append((
                    "エクスプローラーで開く",
                    lambda: self.open_link(card.item["lnk_path"]),
                ))
            if card.item.get("link"):
                entries.append((
                    "保存されているリンク先をコピー",
                    lambda: clip.setText(card.item["link"]),
                ))
        else:
            folder = card.item.get("folder_path") or os.path.dirname(
                card.item["video_path"]
            )
            entries += [
                ("パスをコピー", lambda: self.copy_path(folder)),
                ("フォルダをエクスプローラーで開く", lambda: self.open_folder(folder)),
            ]
        for text, fn in entries:
            menu.addAction(text).triggered.connect(fn)
        menu.exec(pos)
        menu.deleteLater()

    def edit_folder_name(self, card):
        """v3.7: 右クリックから品番・タイトル・出演者を編集して改名する。

        通常カードはフォルダ自体を、ショートカットカードは
        ショートカット (.lnk) の名前を変更する (リンク先フォルダは
        触らない)。「 - ショートカット」の印は付け直す。
        """
        item = card.item
        lnk_path = item.get("lnk_path")
        if lnk_path:
            source = lnk_path
            base = os.path.basename(source)
            stem = base[:-4] if base.lower().endswith(".lnk") else base
            stem, had_suffix = strip_shortcut_suffix(stem)
            note = (
                "ショートカットの名前を変更します。"
                "リンク先のフォルダは変更しません。"
            )
        else:
            source = item.get("folder_path") or os.path.dirname(
                item["video_path"]
            )
            stem = os.path.basename(source)
            had_suffix = False
            note = ""
        model = "" if card.model_no in ("", "（なし）") else card.model_no
        title = (
            "" if card._title_text == "（タイトルなし）" else card._title_text
        )
        dlg = FolderNameEditDialog(
            model, title, card._performers, note, self
        )
        if dlg.exec() != QDialog.Accepted:
            return
        warnings = list(dlg.warnings())
        # フォルダ名自体は255文字までだが、フルパスが260文字を
        # 超えると開けないアプリが出てくるので警告する。
        dest_preview = os.path.join(
            os.path.dirname(source), dlg.built_name()
        )
        if len(dest_preview) >= 260:
            warnings.append(
                f"フルパスが{len(dest_preview)}文字あります。"
                "260文字を超えると開けないアプリがあります。"
            )
        if warnings:
            answer = QMessageBox.question(
                self,
                "命名ルールの警告",
                "命名ルールに合っていない点があります:\n"
                + "\n".join(f"・{w}" for w in warnings)
                + "\n\nこのまま変更しますか?",
            )
            if answer != QMessageBox.Yes:
                return
        new_stem = dlg.built_name()
        if had_suffix:
            new_stem += " - ショートカット"
        new_base = new_stem + (".lnk" if lnk_path else "")
        dest = os.path.join(os.path.dirname(source), new_base)
        if os.path.normcase(dest) == os.path.normcase(source):
            return
        if os.path.exists(dest):
            QMessageBox.warning(
                self,
                "フォルダ名の編集",
                f"同じ名前が既にあります:\n{new_base}",
            )
            return
        try:
            os.rename(source, dest)
        except OSError as e:
            QMessageBox.critical(
                self,
                "フォルダ名の編集",
                f"名前を変更できませんでした:\n{e}",
            )
            return
        # 改名後の並びで読み直す (表示位置はできるだけ保つ)。
        self.on_reload_clicked()

    def open_link(self, lnk_path):
        try:
            if ON_WINDOWS:
                os.startfile(lnk_path)
            elif _is_wsl():
                subprocess.Popen(["explorer.exe", to_win_path(lnk_path)])
            else:
                subprocess.Popen(["xdg-open", lnk_path])
        except Exception as e:
            QMessageBox.critical(
                self, "エラー", f"ショートカットを開けませんでした:\n{e}"
            )

    def copy_path(self, folder):
        try:
            text = to_win_path(folder)
        except Exception:
            text = folder
        QApplication.clipboard().setText(text)

    def open_folder(self, folder):
        try:
            if ON_WINDOWS:
                os.startfile(folder)
            elif _is_wsl():
                subprocess.Popen(["explorer.exe", to_win_path(folder)])
            else:
                subprocess.Popen(["xdg-open", folder])
        except Exception as e:
            QMessageBox.critical(
                self, "エラー", f"フォルダを開けませんでした:\n{e}"
            )

    def _focus_vlc(self, proc, tries=40):
        try:
            wins = vlc_windows()
            own = [h for h, p in wins if p == proc.pid]
            # 修正前: proc.poll() is not None (=プロセス終了済み) のときに
            # 別プロセスの VLC ウィンドウを前面化していた。自分のプロセスの
            # ウィンドウだけを対象にし、まだ起動中 (poll() is None) の場合に
            # リトライする。終了していたらリトライしない。
            hwnd = own[0] if own else None
            if hwnd:
                bring_to_front(hwnd)
                return
        except Exception:
            return
        if tries > 0 and proc.poll() is None:
            QTimer.singleShot(100, lambda: self._focus_vlc(proc, tries - 1))

    def play_default(self, video_path):
        try:
            if ON_WINDOWS:
                path = os.path.abspath(video_path)
                vlc = find_vlc()
                if not vlc:
                    os.startfile(path)
                    return
                allow_foreground()
                proc = subprocess.Popen([vlc, path])
                self._focus_vlc(proc)
                return
            if _is_wsl():
                win_path = to_win_path(video_path)
                vlc = find_vlc()
                if vlc:
                    subprocess.Popen([vlc, win_path])
                else:
                    subprocess.Popen(["explorer.exe", win_path])
            else:
                path = os.path.abspath(video_path)
                vlc = find_vlc()
                if vlc:
                    subprocess.Popen([vlc, path])
                else:
                    subprocess.Popen(["xdg-open", path])
        except Exception as e:
            QMessageBox.critical(
                self, "エラー", f"動画の起動に失敗しました:\n{e}"
            )

    def closeEvent(self, event):
        self._settings.setValue("last_dir", self.parent_dir)
        self._settings.setValue("geometry", self.saveGeometry())
        self._settings.setValue("splitter", self.splitter.saveState())
        if self._popup is not None:
            self._popup.close()
        self.signals.gen += 1
        self.thumb_pool.clear()
        self.thumb_pool.waitForDone(1000)
        QThreadPool.globalInstance().waitForDone(1000)
        super().closeEvent(event)


if __name__ == "__main__":
    if ON_WINDOWS:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Silkey.VideoViewer"
        )
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    window = MiniBrowserApp()
    window.show()
    sys.exit(app.exec())