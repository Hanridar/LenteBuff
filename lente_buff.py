"""Lente Buff — Windows screen magnifier with local NumPy image recognition."""
import ctypes as C
from ctypes import wintypes as W
import json
import math
import time
import threading
import queue
from collections import deque
from riconoscimento import read_ppm, write_ppm, encode_icon, decode_icon, Template, AnimatedTemplate, match_icons
from pathlib import Path
from lingua import tr, set_language, canonical_choice
import sys
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog

BASE = Path(sys.executable if getattr(sys, 'frozen', False) else __file__).resolve().parent
CONFIG = BASE / "impostazioni.json"
DEFAULT = {"sources": [], "position": [32, 32], "zoom": 3, "fps": 12, "layout": "Orizzontale"}
VERSION = "0.9.0-beta"
MAX_SOURCES = 12
MAX_TRACKED = 12
ZOOMS = (1, 1.5, 2, 2.5, 3, 4)
MAX_SEARCH_W = 1100
MAX_SEARCH_H = 240
GAP = 3
MAX_VARIANTS = 2
MODES = ("Standard", "Animato", "Animato tollerante")
RECORD_SECONDS = 15
RECORD_FPS = 20
RECORD_MEMORY = 96*1024*1024
QUICK_SECONDS = 2
QUICK_FPS = 10
QUICK_LIMIT = 5
QUICK_MEMORY = 96*1024*1024


def intersects(a, b):
    x, y, w, h = a
    X, Y, Wd, H = b
    return x < X + Wd and X < x + w and y < Y + H and Y < y + h


def rectangle(a, b):
    x, y = a
    X, Y = b
    return [min(x, X), min(y, Y), abs(X - x), abs(Y - y)]


def ppm_from_bgra(raw, w, h):
    if len(raw) != w * h * 4:
        raise ValueError(tr('Dimensione immagine non valida'))
    rgb = bytearray(w * h * 3)
    rgb[0::3] = raw[2::4]
    rgb[1::3] = raw[1::4]
    rgb[2::3] = raw[0::4]
    return f"P6\n{w} {h}\n255\n".encode() + rgb


def inside(rect,outer):
    x,y,w,h=rect
    X,Y,W,H=outer
    return X<=x and Y<=y and x+w<=X+W and y+h<=Y+H


def zoom_size(n, zoom):
    return math.ceil(n*zoom)


def zoom_photo(pic, zoom):
    if float(zoom).is_integer():
        return pic.zoom(int(zoom))
    return pic.zoom(int(zoom*2)).subsample(2)


def slot_settings(value=None):
    value=value if isinstance(value,dict) else {}
    name=value.get("name")
    zoom=value.get("zoom")
    return {"name":name.strip()[:48] if isinstance(name,str) else "",
            "zoom":zoom if type(zoom) in (int,float) and zoom in ZOOMS else None,
            "hide":value.get("hide") is True, "alert":value.get("alert") is True}


def effective_zooms(cfg, base):
    return [opt["zoom"] if opt["zoom"] is not None else base for opt in cfg["slot_options"]]


def precision_geometry(x,y,w,h,side=41,scale=4):
    # Source pixels remain in screen coordinates; only the floating preview
    # is scaled. Clip near edges and place on the side opposite the pointer.
    cw,ch=min(side,w),min(side,h)
    x,y=max(0,min(x,w-1)),max(0,min(y,h-1))
    sx=max(0,min(x-cw//2,w-cw))
    sy=max(0,min(y-ch//2,h-ch))
    pw,ph=cw*scale,ch*scale
    px=x+24 if x+24+pw+4<=w else x-24-pw-4
    py=y+24 if y+24+ph+26<=h else y-24-ph-26
    px=max(0,min(px,w-pw-4))
    py=max(44,min(py,h-ph-26))
    return sx,sy,cw,ch,px,py,(x-sx)*scale+scale/2,(y-sy)*scale+scale/2


def preview_photo(photo):
    factor=max(1,math.ceil(max(photo.width(),photo.height())/44))
    return photo.subsample(factor) if factor>1 else photo


def clean_profile(data):
    if not isinstance(data, dict):
        data = {}
    boxes = data.get("sources", [data.get("source")])
    if not isinstance(boxes, list):
        boxes = []
    boxes = [r for r in boxes if isinstance(r, list) and len(r) == 4
             and all(type(v) is int for v in r)
             and r[0] >= 0 and r[1] >= 0 and 12 <= r[2] <= 1000 and 12 <= r[3] <= 500]
    pos = data.get("position")
    if not (isinstance(pos, list) and len(pos) == 2 and all(type(v) is int for v in pos)):
        pos = DEFAULT["position"].copy()
    search = data.get("search")
    refs = data.get("templates")
    tracking = (isinstance(search,list) and len(search)==4 and all(type(v) is int for v in search)
                and search[0]>=0 and search[1]>=0 and 20<=search[2]<=MAX_SEARCH_W
                and 20<=search[3]<=MAX_SEARCH_H and isinstance(refs,list)
                and len(boxes)<=MAX_TRACKED and len(refs)==len(boxes))
    if tracking:
        try:
            for r,ref in zip(boxes,refs):
                if not inside(r,search) or r[2]>100 or r[3]>100 or not isinstance(ref,str):
                    raise ValueError()
                Template(decode_icon(ref,r[2],r[3]))
        except (ValueError,TypeError):
            tracking=False
    variants=[[] for _ in boxes[:MAX_SOURCES]]
    if tracking and isinstance(data.get("variants"),list):
        for i,(r,items) in enumerate(zip(boxes,data["variants"])):
            if not isinstance(items,list):
                continue
            for item in items[:MAX_VARIANTS]:
                try:
                    if not isinstance(item,str):
                        continue
                    Template(decode_icon(item,r[2],r[3]))
                    if item!=refs[i] and item not in variants[i]:
                        variants[i].append(item)
                except (ValueError,TypeError):
                    continue
    modes=["Standard"]*min(MAX_SOURCES,len(boxes))
    if tracking and isinstance(data.get("modes"),list):
        for i,mode in enumerate(data["modes"][:len(modes)]):
            if mode in MODES:
                modes[i]=mode
    raw_options=data.get("slot_options")
    raw_options=raw_options if isinstance(raw_options,list) else []
    options=[slot_settings(raw_options[i] if i<len(raw_options) else None)
             for i in range(min(MAX_SOURCES,len(boxes)))]
    free = data.get("free_positions")
    if not isinstance(free,list):
        free=[]
    free = [r for r in free if isinstance(r,list) and len(r)==2 and all(type(v) is int for v in r)][:MAX_SOURCES]
    return dict(sources=boxes[:MAX_SOURCES], position=pos,
                search=search if tracking else None, templates=refs if tracking else [],
                variants=variants, modes=modes, slot_options=options,
                free_positions=free,
                zoom=data.get("zoom") if data.get("zoom") in (1, 1.5, 2, 2.5, 3, 4) else 2,
                fps=data.get("fps") if data.get("fps") in (5, 12, 20) else 12,
                layout=data.get("layout") if data.get("layout") in ("Orizzontale", "Verticale", "Libere") else "Orizzontale")



def append_tracked(cfg, regions, refs):
    """Update only new slots; preserve the saved search and all old settings."""
    n=len(cfg["sources"])
    if not cfg["search"] or not regions or len(regions)!=len(refs) or n+len(regions)>MAX_TRACKED:
        raise ValueError(tr('Non è possibile aggiungere queste icone.'))
    for r,ref in zip(regions,refs):
        if not inside(r,cfg["search"]) or not (12<=r[2]<=100 and 12<=r[3]<=100):
            raise ValueError(tr("Icona fuori dall'area dei buff."))
        Template(decode_icon(ref,r[2],r[3]))
    cfg["sources"].extend([list(r) for r in regions])
    cfg["templates"].extend(refs)
    cfg["modes"].extend(["Standard"]*len(regions))
    cfg["variants"].extend([[] for _ in regions])
    cfg["slot_options"].extend([slot_settings() for _ in regions])
    cfg["free_positions"]=cfg["free_positions"][:n]


def remove_tracked(cfg, index):
    if not cfg["search"] or not 0<=index<len(cfg["sources"]):
        raise ValueError(tr('Icona non valida.'))
    for key in ("sources","templates","variants","modes","slot_options","free_positions"):
        if index<len(cfg[key]):
            cfg[key].pop(index)


def replace_slot_crop(cfg,index,r,ref=None):
    if not 0<=index<len(cfg["sources"]) or len(r)!=4 or any(type(v) is not int for v in r):
        raise ValueError(tr('Ritaglio non valido.'))
    if r[0]<0 or r[1]<0 or not (12<=r[2]<=1000 and 12<=r[3]<=500):
        raise ValueError(tr('Ritaglio non valido.'))
    if cfg["search"]:
        if not inside(r,cfg["search"]) or r[2]>100 or r[3]>100 or ref is None:
            raise ValueError(tr("Ritaglio fuori dall'area dei buff."))
        pixels=decode_icon(ref,r[2],r[3])
        Template(pixels)
        mode=cfg["modes"][index]
        if mode!="Standard": AnimatedTemplate(pixels,mode=="Animato tollerante")
        cfg["templates"][index]=ref
        cfg["variants"][index]=[] # old imagery may no longer correspond to the crop
    cfg["sources"][index]=list(r)


def trim_slot_crop(cfg,index,margins):
    """Trim stored RGB pixels, including variants, without recapturing the screen."""
    if not cfg["search"] or not 0<=index<len(cfg["sources"]):
        raise ValueError(tr("Il buff non ha un'immagine salvata."))
    if len(margins)!=4 or any(type(v) is not int or v<0 for v in margins):
        raise ValueError(tr('I margini devono essere pixel interi non negativi.'))
    l,t,r,b=margins
    x,y,w,h=cfg["sources"][index]
    nw,nh=w-l-r,h-t-b
    if nw<12 or nh<12:
        raise ValueError(tr('Il ritaglio deve essere almeno 12×12 pixel.'))
    if not any(margins):
        return
    def trim(encoded):
        pixels=decode_icon(encoded,w,h)[t:h-b,l:w-r]
        Template(pixels)
        return encode_icon(pixels)
    ref=trim(cfg["templates"][index])
    variants=[]
    for old in cfg["variants"][index]:
        v=trim(old)
        if v!=ref and v not in variants:
            variants.append(v)
    mode=cfg["modes"][index]
    if mode!="Standard":
        AnimatedTemplate(decode_icon(ref,nw,nh),mode=="Animato tollerante")
    # Commit only after all reference and variant checks succeed.
    cfg["sources"][index]=[x+l,y+t,nw,nh]
    cfg["templates"][index]=ref
    cfg["variants"][index]=variants


def adjust_rectangle(r, dx, dy, handle, bounds):
    """Move or resize a rectangle, keeping it inside the allowed bounds."""
    x,y,w,h=r
    bx,by,bw,bh=bounds
    right,bottom=x+w,y+h
    if handle=="move":
        return [max(bx,min(x+dx,bx+bw-w)),max(by,min(y+dy,by+bh-h)),w,h]
    if "w" in handle: x=max(bx,min(x+dx,right-12))
    if "e" in handle: right=min(bx+bw,max(x+12,right+dx))
    if "n" in handle: y=max(by,min(y+dy,bottom-12))
    if "s" in handle: bottom=min(by+bh,max(y+12,bottom+dy))
    return [x,y,right-x,bottom-y]


def relocate_search(cfg, area):
    if (not cfg["search"] or len(area)!=4 or any(type(v) is not int for v in area)
            or area[0]<0 or area[1]<0 or not (20<=area[2]<=MAX_SEARCH_W and 20<=area[3]<=MAX_SEARCH_H)):
        raise ValueError(tr('Area non valida.'))
    x,y,w,h=area
    if any(r[2]>w or r[3]>h for r in cfg["sources"]):
        raise ValueError(tr("L'area deve contenere almeno le dimensioni di ogni icona."))
    cfg["sources"]=[adjust_rectangle(r,0,0,"move",area) for r in cfg["sources"]]
    cfg["search"]=list(area)


def profile_export(name, cfg):
    return {"format":"LenteBuff-profile","version":1,"name":name,"profile":clean_profile(cfg)}


def profile_import(data):
    if not isinstance(data,dict) or data.get("format")!="LenteBuff-profile" or data.get("version")!=1:
        raise ValueError(tr('File profilo non riconosciuto.'))
    original=data.get("profile")
    if not isinstance(original,dict):
        raise ValueError(tr('Profilo non valido.'))
    cfg=clean_profile(original)
    if (cfg["sources"]!=original.get("sources") or (original.get("search") and not cfg["search"])
            or cfg["templates"]!=original.get("templates",[]) or cfg["variants"]!=original.get("variants",cfg["variants"])):
        raise ValueError(tr('Coordinate o immagini del profilo non valide.'))
    name=data.get("name")
    return (name.strip()[:60] if isinstance(name,str) and name.strip() else "Importato"),cfg


class CaptureInbox:
    """Bounded, session-only snapshots. Never writes captures to disk."""
    def __init__(self):
        self.items=deque()
        self.bytes=0

    def add(self, profile, area, frames):
        frames=tuple(frames)
        size=sum(map(len,frames))
        if not frames or size>QUICK_MEMORY:
            raise ValueError(tr('Cattura vuota o troppo grande.'))
        while self.items and (len(self.items)>=QUICK_LIMIT or self.bytes+size>QUICK_MEMORY):
            self.bytes-=self.items.popleft()["size"]
        self.items.append(dict(profile=profile,area=tuple(area),frames=frames,
                               size=size,stamp=time.strftime("%H:%M:%S")))
        self.bytes+=size

    def clear(self):
        self.items.clear()
        self.bytes=0


def captured_icon(capture, frame_index, rect):
    """Return original-screen coordinates and validated reference, from frozen pixels."""
    if len(rect)!=4 or any(type(v) is not int for v in rect):
        raise ValueError(tr('Coordinate non valide.'))
    x,y,w,h=rect
    ax,ay,aw,ah=capture["area"]
    if not (12<=w<=100 and 12<=h<=100 and inside(rect,[0,0,aw,ah])):
        raise ValueError(tr("Ritaglio non valido: 12–100 px, dentro l'area buff."))
    pixels=read_ppm(capture["frames"][frame_index])
    if pixels.shape[:2]!=(ah,aw):
        raise ValueError(tr('Dimensione della cattura non valida.'))
    crop=pixels[y:y+h,x:x+w]
    Template(crop)
    return [ax+x,ay+y,w,h],encode_icon(crop)


def add_captured_variant(cfg,slot,ref):
    if not cfg["search"] or not 0<=slot<len(cfg["sources"]):
        raise ValueError(tr('Buff non valido.'))
    r=cfg["sources"][slot]
    Template(decode_icon(ref,r[2],r[3]))
    variants=cfg["variants"][slot]
    if ref==cfg["templates"][slot] or ref in variants:
        raise ValueError(tr('Immagine già presente.'))
    if len(variants)>=MAX_VARIANTS:
        raise ValueError(tr('Limite varianti raggiunto. Rimuovine una nelle impostazioni di apprendimento.'))
    variants.append(ref)


class GlobalHotkey:
    """Register OS shortcuts, never inspect game inputs or send keystrokes."""
    KEYS=((1,0x4003,"L","toggle"),(2,0x4003,"A","capture"),(3,0x4007,"A","sequence"))
    def __init__(self):
        self.events=queue.SimpleQueue()
        self.stop=threading.Event()
        self.thread=threading.Thread(target=self.worker,daemon=True)
        self.thread.start()

    def worker(self):
        registered={}
        try:
            u=C.WinDLL("user32",use_last_error=True)
            u.RegisterHotKey.argtypes=[W.HWND,C.c_int,W.UINT,W.UINT]
            u.RegisterHotKey.restype=W.BOOL
            u.UnregisterHotKey.argtypes=[W.HWND,C.c_int]
            u.PeekMessageW.argtypes=[C.POINTER(W.MSG),W.HWND,W.UINT,W.UINT,W.UINT]
            u.PeekMessageW.restype=W.BOOL
            msg=W.MSG()
            u.PeekMessageW(C.byref(msg),None,0,0,0)
            for ident,mods,key,name in self.KEYS:
                if u.RegisterHotKey(None,ident,mods,ord(key)):
                    registered[ident]=name
                else:
                    self.events.put("unavailable:"+name)
            while registered and not self.stop.wait(.025):
                while u.PeekMessageW(C.byref(msg),None,0,0,1):
                    if msg.message==0x0312 and msg.wParam in registered:
                        self.events.put(registered[msg.wParam])
        except (OSError,AttributeError):
            for _,_,_,name in self.KEYS:
                self.events.put("unavailable:"+name)
        finally:
            for ident in registered:
                u.UnregisterHotKey(None,ident)


def load_language():
    try:
        lang=json.loads(CONFIG.read_text(encoding="utf-8")).get("language","it")
        return lang if lang in ("it","en") else "it"
    except (OSError,ValueError,TypeError,AttributeError):
        return "it"


def load_config():
    try:
        data = json.loads(CONFIG.read_text(encoding="utf-8"))
        if isinstance(data.get("profiles"), dict) and data["profiles"]:
            profiles = {name: clean_profile(p) for name, p in data["profiles"].items()
                        if isinstance(name, str) and name.strip()}
            if profiles:
                active = data.get("active")
                return (active if isinstance(active, str) and active in profiles else next(iter(profiles))), profiles
        return "Druido", {"Druido": clean_profile(data)}
    except (OSError, ValueError, TypeError, AttributeError):
        return "Druido", {"Druido": clean_profile({})}


def tile_layout(sources, zoom, layout, zooms=None):
    """Return canvas size and destination rectangles, without source-screen gaps."""
    sizes = [(zoom_size(r[2],z), zoom_size(r[3],z)) for r,z in zip(sources,zooms if zooms is not None else [zoom]*len(sources))]
    if not sizes:
        return (0, 0), []
    horizontal = layout == "Orizzontale"
    width = sum(w for w,h in sizes) + GAP*(len(sizes)+1) if horizontal else max(w for w,h in sizes)+2*GAP
    height = max(h for w,h in sizes)+2*GAP if horizontal else sum(h for w,h in sizes)+GAP*(len(sizes)+1)
    result = []
    cursor = GAP
    for w,h in sizes:
        x = cursor if horizontal else (width-w)//2
        y = (height-h)//2 if horizontal else cursor
        result.append((x,y,w,h))
        cursor += (w if horizontal else h)+GAP
    return (width,height), result


class BITMAPINFOHEADER(C.Structure):
    _fields_ = [("biSize", W.DWORD), ("biWidth", W.LONG), ("biHeight", W.LONG),
                ("biPlanes", W.WORD), ("biBitCount", W.WORD),
                ("biCompression", W.DWORD), ("biSizeImage", W.DWORD),
                ("biXPelsPerMeter", W.LONG), ("biYPelsPerMeter", W.LONG),
                ("biClrUsed", W.DWORD), ("biClrImportant", W.DWORD)]


class BITMAPINFO(C.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("colors", W.DWORD * 1)]


class WindowsScreen:
    """Capture pixels via the desktop device context, never a game process."""
    def __init__(self):
        self.u = C.WinDLL("user32", use_last_error=True)
        self.g = C.WinDLL("gdi32", use_last_error=True)
        try:
            self.u.SetProcessDpiAwarenessContext.argtypes = [C.c_void_p]
            self.u.SetProcessDpiAwarenessContext.restype = W.BOOL
            if not self.u.SetProcessDpiAwarenessContext(C.c_void_p(-4)):
                self.u.SetProcessDPIAware()
        except AttributeError:
            self.u.SetProcessDPIAware()
        self._bind(self.u, "GetDC", W.HDC, W.HWND)
        self._bind(self.u, "ReleaseDC", C.c_int, W.HWND, W.HDC)
        self._bind(self.g, "CreateCompatibleDC", W.HDC, W.HDC)
        self._bind(self.g, "CreateDIBSection", W.HBITMAP, W.HDC,
                   C.POINTER(BITMAPINFO), W.UINT, C.POINTER(C.c_void_p), W.HANDLE, W.DWORD)
        self._bind(self.g, "SelectObject", W.HANDLE, W.HDC, W.HANDLE)
        self._bind(self.g, "DeleteObject", W.BOOL, W.HANDLE)
        self._bind(self.g, "DeleteDC", W.BOOL, W.HDC)
        self._bind(self.g, "BitBlt", W.BOOL, W.HDC, C.c_int, C.c_int, C.c_int,
                   C.c_int, W.HDC, C.c_int, C.c_int, W.DWORD)
        self._bind(self.u, "GetAncestor", W.HWND, W.HWND, W.UINT)
        self._bind(self.u, "GetWindowLongW", W.LONG, W.HWND, C.c_int)
        self._bind(self.u, "SetWindowLongW", W.LONG, W.HWND, C.c_int, W.LONG)
        self._bind(self.u, "SetLayeredWindowAttributes", W.BOOL, W.HWND, W.DWORD, W.BYTE, W.DWORD)
        self._bind(self.u, "SetWindowPos", W.BOOL, W.HWND, W.HWND, C.c_int, C.c_int, C.c_int, C.c_int, W.UINT)

    @staticmethod
    def _bind(dll, name, result, *args):
        f = getattr(dll, name)
        f.restype, f.argtypes = result, args

    def dimensions(self):
        return self.u.GetSystemMetrics(0), self.u.GetSystemMetrics(1)

    def capture(self, box):
        x, y, w, h = box
        dc = self.u.GetDC(None)
        if not dc:
            raise OSError(tr('Cattura desktop non disponibile'))
        mem = bitmap = old = None
        try:
            mem = self.g.CreateCompatibleDC(dc)
            if not mem:
                raise OSError(tr('Impossibile creare la superficie'))
            info = BITMAPINFO()
            info.bmiHeader = BITMAPINFOHEADER(C.sizeof(BITMAPINFOHEADER), w, -h,
                                             1, 32, 0, 0, 0, 0, 0, 0)
            pixels = C.c_void_p()
            bitmap = self.g.CreateDIBSection(dc, C.byref(info), 0, C.byref(pixels), None, 0)
            if not bitmap or not pixels.value:
                raise OSError(tr("Impossibile creare l'immagine"))
            old = self.g.SelectObject(mem, bitmap)
            if not old or old == C.c_void_p(-1).value:
                old = None
                raise OSError(tr("Impossibile selezionare l'immagine"))
            if not self.g.BitBlt(mem, 0, 0, w, h, dc, x, y, 0x00CC0020):
                raise OSError(tr('Cattura non riuscita'))
            self.g.GdiFlush()
            return ppm_from_bgra(C.string_at(pixels, w * h * 4), w, h)
        finally:
            if old:
                self.g.SelectObject(mem, old)
            if bitmap:
                self.g.DeleteObject(bitmap)
            if mem:
                self.g.DeleteDC(mem)
            self.u.ReleaseDC(None, dc)

    def clickthrough(self, widget, active):
        # Wait until Tk has created the native top-level wrapper.
        widget.update_idletasks()
        hwnd = self.u.GetAncestor(widget.winfo_id(), 2) or widget.winfo_id()
        style = self.u.GetWindowLongW(hwnd, -20)
        transparent, noactivate, layered = 0x20, 0x08000000, 0x80000
        desired = (style | transparent | noactivate | layered) if active else (style & ~(transparent | noactivate))
        C.set_last_error(0)
        old = self.u.SetWindowLongW(hwnd, -20, desired)
        if not old and C.get_last_error():
            return False
        if active and not self.u.SetLayeredWindowAttributes(hwnd, 0, 255, 2):
            return False
        # Apply extended style to the actual wrapper (rather than the Tk child).
        self.u.SetWindowPos(hwnd, None, 0,0,0,0, 0x0001|0x0002|0x0004|0x0010|0x0020)
        actual=self.u.GetWindowLongW(hwnd,-20)
        return bool(actual & transparent)==bool(active)


def capture_preview_geometry(rect,aw,ah,limit_w=260,limit_h=190):
    """Stable pixel mapping for a selected crop plus six pixels of context."""
    x,y,w,h=rect
    sx,sy=max(0,x-6),max(0,y-6)
    ex,ey=min(aw,x+w+6),min(ah,y+h+6)
    cw,ch=ex-sx,ey-sy
    z=max(1,min(6,limit_w//max(1,cw),limit_h//max(1,ch)))
    return sx,sy,cw,ch,z


def capture_crop_handle(rect,x,y,slop=2):
    """Identify a resize edge/corner or the movable interior."""
    a,b,w,h=rect
    if not (a-slop<=x<=a+w+slop and b-slop<=y<=b+h+slop):
        return None
    hpart="w" if abs(x-a)<=slop else "e" if abs(x-a-w)<=slop else ""
    vpart="n" if abs(y-b)<=slop else "s" if abs(y-b-h)<=slop else ""
    return vpart+hpart or "move"


def capture_crop_valid(rect,aw,ah):
    return 12<=rect[2]<=100 and 12<=rect[3]<=100 and inside(rect,[0,0,aw,ah])


def make_capture_canvas(body,aw,ah,sw,sh,scale):
    """The canvas must be a child of its containing frame, not its sibling."""
    image_row=ttk.Frame(body)
    image_row.pack(fill="x")
    canvas=tk.Canvas(image_row,width=min(aw*scale,sw-100),
                     height=min(ah*scale,200,max(90,sh-650)),
                     bg="#111820",highlightthickness=0,cursor="crosshair",
                     scrollregion=(0,0,aw*scale,ah*scale))
    vscroll=ttk.Scrollbar(image_row,orient="vertical",command=canvas.yview)
    vscroll.pack(side="right",fill="y")
    canvas.pack(side="left",fill="x",expand=True)
    canvas.configure(yscrollcommand=vscroll.set)
    scrollbar=ttk.Scrollbar(body,orient="horizontal",command=canvas.xview)
    scrollbar.pack(fill="x")
    canvas.configure(xscrollcommand=scrollbar.set)
    return canvas


class App:
    def __init__(self, screen):
        self.screen = screen
        self.active, self.profiles = load_config()
        self.language=load_language()
        set_language(self.language)
        self.cfg = self.profiles[self.active]
        self.root = tk.Tk()
        self.root.title("Lente Buff 0.9.0 • Beta")
        self.root.geometry("880x700")
        try: self.root.iconbitmap(str(Path(getattr(sys,"_MEIPASS",BASE))/"lentebuff.ico"))
        except tk.TclError: pass
        self.root.minsize(730, 640)
        self.configure_theme()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.overlay = tk.Toplevel(self.root)
        self.overlay.withdraw()
        self.overlay.overrideredirect(True)
        self.overlay.attributes("-topmost", True)
        self.overlay.configure(bg="#10141a")
        self.canvas = tk.Canvas(self.overlay, bg="#10141a", highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<ButtonPress-1>", self.drag_start)
        self.canvas.bind("<B1-Motion>", self.drag_move)
        self.canvas.bind("<ButtonRelease-1>", self.drag_end)
        self.zoom = tk.DoubleVar(value=self.cfg["zoom"])
        self.fps = tk.IntVar(value=self.cfg["fps"])
        self.layout = tk.StringVar(value=tr(self.cfg["layout"]))
        self.profile = tk.StringVar(value=self.active)
        self.lock = tk.BooleanVar(value=False)
        self.status = tk.StringVar()
        self.count = tk.StringVar()
        self.visible = False
        self.selecting = False
        self.selector = None
        self.timer = None
        self.selection_timer = None
        self.photos = []
        self.drag_origin = None
        self.bounds = (0, 0)
        self.tiles = []
        self.free_windows = []
        self.shown_slots=set()
        self.matcher = []
        self.training = False
        self.adding = False
        self.selection_was_visible = False
        self.free_drag = None
        self.recording=False
        self.record_timer=None
        self.rearea=False
        self.reslot=None
        self.alert_until={}
        self.last_found=set()
        self.hotkey_note=tk.StringVar(value=tr('Ctrl+Alt+L  Lente   |   Ctrl+Alt+A  Foto   |   Ctrl+Alt+Shift+A  Sequenza'))
        self.unavailable_keys=set()
        self.inbox=CaptureInbox()
        self.capture_note=tk.StringVar(value=tr('Nessuna cattura in questa sessione.'))
        self.quick_timer=None
        self.quick_active=False
        self.build_controls()
        self.hotkey=GlobalHotkey()
        self.hotkey_timer=self.root.after(70,self.poll_hotkey)
        self.update_status()

    def configure_theme(self):
        bg,card,fg,muted,accent="#111820","#1b2632","#e9f1f5","#a3b6c4","#69d9ce"
        self.root.configure(bg=bg)
        self.root.option_add("*Font","{Segoe UI} 10")
        self.root.option_add("*Toplevel.background",bg)
        self.root.option_add("*Listbox.background",card)
        self.root.option_add("*Listbox.foreground",fg)
        self.root.option_add("*Scale.background",bg)
        self.root.option_add("*Scale.foreground",fg)
        style=ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".",background=bg,foreground=fg,font=("Segoe UI",10),
                        fieldbackground=card,troughcolor=card,bordercolor="#344553",
                        lightcolor=card,darkcolor=card)
        style.configure("TFrame",background=bg)
        style.configure("Card.TFrame",background=card)
        style.configure("TLabel",background=bg,foreground=fg)
        style.configure("Muted.TLabel",foreground=muted)
        style.configure("Heading.TLabel",font=("Segoe UI",13,"bold"))
        style.configure("Title.TLabel",font=("Segoe UI",25,"bold"),foreground=fg)
        style.configure("TButton",background=card,foreground=fg,padding=(10,6),borderwidth=1)
        style.map("TButton",background=[("active","#314451"),("disabled","#17202a")],
                  foreground=[("disabled","#7a8995")])
        style.configure("Accent.TButton",background="#166c67",foreground="#ffffff",font=("Segoe UI",10,"bold"))
        style.map("Accent.TButton",background=[("active","#21877e"),("disabled","#273b40")])
        style.configure("TCombobox",fieldbackground=card,background=card,foreground=fg,arrowcolor=fg)
        style.map("TCombobox",fieldbackground=[("readonly",card)],foreground=[("readonly",fg)])
        style.configure("TEntry",fieldbackground=card,foreground=fg,insertcolor=fg)
        style.configure("TCheckbutton",background=bg,foreground=fg)
        style.map("TCheckbutton",background=[("active",bg)])
        style.configure("Treeview",rowheight=48,background=card,fieldbackground=card,
                        foreground=fg,borderwidth=0)
        style.configure("Treeview.Heading",background="#263643",foreground=fg,padding=7)
        style.map("Treeview",background=[("selected","#24574f")],foreground=[("selected","#ffffff")])
        self.root.option_add("*TCombobox*Listbox.background",card)
        self.root.option_add("*TCombobox*Listbox.foreground",fg)

    def build_controls(self):
        body=ttk.Frame(self.root,padding=19)
        body.pack(fill="both",expand=True)
        header=ttk.Frame(body)
        header.pack(fill="x",pady=(0,12))
        title=ttk.Frame(header)
        title.pack(side="left",fill="x",expand=True)
        ttk.Label(title,text="Lente Buff",style="Title.TLabel").pack(anchor="w")
        ttk.Label(title,text=tr('Ingrandisci e segui le icone che ti interessano.'),style="Muted.TLabel").pack(anchor="w")
        ttk.Label(header,text="0.9.0 BETA",foreground="#69d9ce",font=("Segoe UI",10,"bold")).pack(side="right",anchor="n",pady=8)
        row=ttk.Frame(body)
        row.pack(fill="x",pady=(0,10))
        ttk.Label(row,text=tr('Profilo')).pack(side="left")
        self.profile_box=ttk.Combobox(row,state="readonly",textvariable=self.profile,values=list(self.profiles),width=16)
        self.profile_box.pack(side="left",fill="x",expand=True,padx=8)
        self.profile_box.bind("<<ComboboxSelected>>",self.switch_profile)
        for label,action in ((tr('Nuovo'),self.new_profile),(tr('Duplica'),lambda:self.new_profile(True)),
                             (tr('Importa'),self.import_profile),(tr('Esporta'),self.export_profile)):
            ttk.Button(row,text=label,command=action).pack(side="left",padx=(3,0))
        ttk.Separator(body).pack(fill="x",pady=(0,12))
        content=ttk.Frame(body)
        content.pack(fill="both",expand=True)
        left=ttk.Frame(content)
        left.pack(side="left",fill="both",expand=True,padx=(0,15))
        right=ttk.Frame(content,width=240)
        right.pack(side="right",fill="y")
        ttk.Label(left,text=tr('I tuoi buff'),style="Heading.TLabel").pack(anchor="w")
        ttk.Label(left,textvariable=self.count,style="Muted.TLabel").pack(anchor="w",pady=(2,6))
        treebox=ttk.Frame(left)
        treebox.pack(fill="both",expand=True)
        self.buff_tree=ttk.Treeview(treebox,columns=("mode","zoom"),show="tree headings",selectmode="browse",height=4)
        self.buff_tree.heading("#0",text=tr('Icona / nome'))
        self.buff_tree.heading("mode",text=tr('Modalità'))
        self.buff_tree.heading("zoom",text="Zoom")
        self.buff_tree.column("#0",width=155,minwidth=108,stretch=True)
        self.buff_tree.column("mode",width=125,minwidth=92)
        self.buff_tree.column("zoom",width=68,minwidth=55,stretch=False)
        scroll=ttk.Scrollbar(treebox,orient="vertical",command=self.buff_tree.yview)
        self.buff_tree.configure(yscrollcommand=scroll.set)
        self.buff_tree.pack(side="left",fill="both",expand=True)
        scroll.pack(side="right",fill="y")
        self.buff_tree.bind("<Double-1>",lambda e:self.edit_selected())
        actions=ttk.Frame(left)
        actions.pack(fill="x",pady=7)
        ttk.Button(actions,text=tr('+ Aggiungi buff'),style="Accent.TButton",command=lambda:self.begin_selection(True,adding=bool(self.cfg["sources"]))).pack(side="left",fill="x",expand=True)
        ttk.Button(actions,text=tr('Modifica'),command=self.edit_selected).pack(side="left",padx=4)
        ttk.Button(actions,text=tr('Rimuovi'),command=self.remove_selected).pack(side="left")
        ttk.Button(left,text=tr('Impara icone e area buff (3 sec)'),command=lambda:self.begin_selection(True)).pack(fill="x",pady=(0,4))
        ttk.Button(left,text=tr('Modifica area buff (mantieni icone)'),command=lambda:self.begin_selection(True,rearea=True)).pack(fill="x",pady=(0,4))
        ttk.Button(left,text=tr('Selezione fissa / cambia regioni (3 sec)'),command=self.begin_selection).pack(fill="x",pady=(0,4))
        ttk.Button(left,text=tr('Apprendi altre immagini di un buff (15 sec)'),command=self.choose_learning_slot).pack(fill="x")
        ttk.Label(right,text=tr('Lente'),style="Heading.TLabel").pack(anchor="w")
        for label,var,values in ((tr('Zoom globale'),self.zoom,ZOOMS),("FPS",self.fps,(5,12,20)),
                                  (tr('Disposizione'),self.layout,tuple(tr(v) for v in ("Orizzontale","Verticale","Libere")))):
            line=ttk.Frame(right)
            line.pack(fill="x",pady=(6,0))
            ttk.Label(line,text=label).pack(side="left")
            box=ttk.Combobox(line,state="readonly",width=12,values=values,textvariable=var)
            box.pack(side="right",padx=(8,0))
            box.bind("<<ComboboxSelected>>",self.changed)
        self.toggle_button=ttk.Button(right,text=tr('Mostra lente'),style="Accent.TButton",command=self.toggle)
        self.toggle_button.pack(fill="x",pady=(10,5))
        ttk.Checkbutton(right,text=tr('Blocca / lascia passare i clic'),variable=self.lock,command=self.apply_lock).pack(anchor="w",pady=3)
        ttk.Button(right,text=tr('Ripristina posizione'),command=self.reset_position).pack(fill="x",pady=(5,0))
        ttk.Separator(right).pack(fill="x",pady=12)
        ttk.Label(right,text=tr('Catture rapide'),style="Heading.TLabel").pack(anchor="w")
        ttk.Label(right,text=tr('Acquisisci in gioco, ritaglia dopo.'),style="Muted.TLabel",wraplength=238).pack(anchor="w",pady=(3,7))
        self.inbox_button=ttk.Button(right,text=tr('Rivedi catture (0)'),command=self.review_inbox)
        self.inbox_button.pack(fill="x")
        ttk.Label(right,textvariable=self.capture_note,wraplength=238,style="Muted.TLabel").pack(anchor="w",pady=8)
        ttk.Separator(body).pack(fill="x",pady=(10,8))
        ttk.Label(body,textvariable=self.status,foreground="#69d9ce",wraplength=740).pack(anchor="w")
        ttk.Label(body,textvariable=self.hotkey_note,style="Muted.TLabel",wraplength=740).pack(anchor="w",pady=(4,0))
        language_row=ttk.Frame(right)
        language_row.pack(fill="x",pady=(6,0))
        ttk.Label(language_row,text="Language / Lingua").pack(side="left")
        choice=tk.StringVar(value="English" if self.language=="en" else "Italiano")
        language_box=ttk.Combobox(language_row,state="readonly",width=9,values=("Italiano","English"),textvariable=choice)
        language_box.pack(side="right")
        def select_language(_event=None):
            new="en" if choice.get()=="English" else "it"
            if new==self.language: return
            self.language=new
            self.save()
            messagebox.showinfo("Language / Lingua","Close and reopen Lente Buff to apply the language.\nChiudi e riapri Lente Buff per cambiare lingua.",parent=self.root)
        language_box.bind("<<ComboboxSelected>>",select_language)
        self.tree_photos=[]
        self.refresh_buffs()

    def refresh_buffs(self):
        tree=self.buff_tree
        old=tree.selection()
        tree.delete(*tree.get_children())
        self.tree_photos=[]
        for i,r in enumerate(self.cfg["sources"]):
            opt=self.cfg["slot_options"][i]
            kwargs={}
            if self.cfg["search"]:
                try:
                    photo=preview_photo(tk.PhotoImage(data=write_ppm(decode_icon(self.cfg["templates"][i],r[2],r[3])),format="PPM"))
                    self.tree_photos.append(photo)
                    kwargs["image"]=photo
                except (ValueError,tk.TclError):
                    pass
            tree.insert("","end",iid=str(i),text=self.slot_name(i),
                        values=(tr(self.cfg["modes"][i]) if self.cfg["search"] else tr('Fissa'),
                                f'{opt["zoom"]:g}×' if opt["zoom"] is not None else tr('Globale')),**kwargs)
        if old and tree.exists(old[0]): tree.selection_set(old[0])
        elif tree.get_children(): tree.selection_set(tree.get_children()[0])

    def selected_slot(self):
        sel=self.buff_tree.selection()
        return int(sel[0]) if sel else None

    def edit_selected(self):
        i=self.selected_slot()
        if i is not None: self.choose_modes(i)

    def remove_selected(self):
        i=self.selected_slot()
        if i is None or self.selecting or self.recording: return
        if not messagebox.askyesno(tr('Rimuovi buff'),(tr('Rimuovere ') + f'{self.slot_name(i)}' + '?'),parent=self.root): return
        was_visible=self.visible
        self.hide()
        if self.cfg["search"]:
            remove_tracked(self.cfg,i)
        else:
            for field in ("sources","variants","modes","slot_options","free_positions"):
                if i<len(self.cfg[field]): self.cfg[field].pop(i)
        self.save()
        self.update_status()
        if was_visible and self.cfg["sources"]: self.show()

    def valid_sources(self):
        sw, sh = self.screen.dimensions()
        return (not self.cfg["search"] or inside(self.cfg["search"],[0,0,sw,sh])) and bool(self.cfg["sources"]) and all(
            0 <= x and 0 <= y and 12 <= w <= 1000 and 12 <= h <= 500 and x+w <= sw and y+h <= sh
            for x,y,w,h in self.cfg["sources"])

    def update_status(self):
        self.refresh_buffs()
        self.count.set((f"{len(self.cfg['sources'])}" + '/' + f"{(MAX_TRACKED if self.cfg['search'] else MAX_SOURCES)}" + tr(' icone • ') + f"{(tr('Riconoscimento') if self.cfg['search'] else tr('Coordinate fisse'))}"))
        self.status.set(tr('Premi Mostra lente.') if self.valid_sources() else tr('Seleziona le icone da ingrandire.'))

    def save(self):
        self.refresh_buffs()
        self.cfg.update(zoom=self.zoom.get(), fps=self.fps.get(), layout=canonical_choice(self.layout.get(),("Orizzontale","Verticale","Libere")))
        try:
            tmp = CONFIG.with_suffix(".tmp")
            tmp.write_text(json.dumps({"active": self.active, "profiles": self.profiles, "language": self.language},
                                      indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(CONFIG)
        except OSError as err:
            self.status.set((tr('Salvataggio non riuscito: ') + f'{err}'))

    def activate_profile(self, name):
        self.hide()
        self.active = name
        self.cfg = self.profiles[name]
        self.profile.set(name)
        self.zoom.set(self.cfg["zoom"])
        self.fps.set(self.cfg["fps"])
        self.layout.set(tr(self.cfg["layout"]))
        self.lock.set(False)
        self.update_status()
        self.save()

    def switch_profile(self, _event=None):
        name = self.profile.get()
        if name != self.active and name in self.profiles:
            self.save()
            self.activate_profile(name)

    def new_profile(self, duplicate=False):
        name = simpledialog.askstring(tr('Profilo'), tr('Nome del profilo:'), parent=self.root)
        if not name or not name.strip():
            return
        name = name.strip()[:60]
        if name in self.profiles:
            messagebox.showwarning(tr('Profilo'), tr('Esiste già un profilo con questo nome.'), parent=self.root)
            return
        self.save()
        self.profiles[name] = clean_profile(json.loads(json.dumps(self.cfg)) if duplicate else {})
        self.profile_box.configure(values=list(self.profiles))
        self.activate_profile(name)

    def poll_hotkey(self):
        while True:
            try: event=self.hotkey.events.get_nowait()
            except queue.Empty: break
            if event.startswith("unavailable:"):
                self.unavailable_keys.add(event.split(":",1)[1])
                keys={"toggle":"Ctrl+Alt+L","capture":"Ctrl+Alt+A","sequence":"Ctrl+Alt+Shift+A"}
                self.hotkey_note.set(tr('Scorciatoie non disponibili: ')+", ".join(keys[k] for k in sorted(self.unavailable_keys)))
            elif not self.selecting and not self.recording and not self.root.grab_current():
                if event=="toggle":
                    self.toggle()
                elif event in ("capture","sequence"):
                    self.start_quick_capture(event=="sequence")
        self.hotkey_timer=self.root.after(70,self.poll_hotkey)

    def update_inbox(self,note):
        self.inbox_button.configure(text=(tr('Rivedi catture (') + f'{len(self.inbox.items)}' + ')'))
        self.capture_note.set(note)

    def quick_area_allowed(self,area):
        sw,sh=self.screen.dimensions()
        if not inside(area,[0,0,sw,sh]): return False
        return not (self.visible and any(intersects(area,b) for b in self.overlay_bounds()))

    def start_quick_capture(self,sequence=False):
        if self.quick_active or self.selecting or self.recording: return
        if not self.cfg["search"]:
            self.update_inbox(tr("Prima impara l'intera area dei buff."))
            return
        profile=self.active
        area=list(self.cfg["search"])
        if not self.quick_area_allowed(area):
            self.update_inbox(tr("Area non disponibile: sposta la lente fuori dall'area buff."))
            return
        self.quick_active=True
        frames=[]
        started=time.monotonic()
        limit=QUICK_SECONDS*QUICK_FPS if sequence else 1
        self.update_inbox(tr('Acquisizione in corso…') if sequence else tr('Cattura…'))
        def finish(error=None):
            self.quick_active=False
            self.quick_timer=None
            if error:
                self.update_inbox(error)
                return
            try:
                self.inbox.add(profile,area,frames)
                self.update_inbox((tr('Cattura salvata • ') + f'{len(frames)}' + tr(' fotogrammi. Rivedila dopo il combattimento.')))
            except ValueError as err:
                self.update_inbox(str(err))
        def tick():
            if self.active!=profile or self.cfg["search"]!=area or self.selecting or self.recording or self.root.grab_current() or not self.quick_area_allowed(area):
                finish(tr('Acquisizione interrotta: profilo, area o lente cambiati.'))
                return
            frame_start=time.monotonic()
            try:
                frames.append(self.screen.capture(area))
            except OSError as err:
                finish((tr('Cattura non riuscita: ') + f'{err}'))
                return
            if len(frames)>=limit or time.monotonic()-started>=QUICK_SECONDS:
                finish()
                return
            # No catch-up bursts after a slow capture.
            self.quick_timer=self.root.after(max(1,round(1000/QUICK_FPS-(time.monotonic()-frame_start)*1000)),tick)
        tick()

    def review_inbox(self):
        if self.quick_active or self.selecting or self.recording: return
        if not self.inbox.items:
            messagebox.showinfo(tr('Catture rapide'),tr('In gioco premi Ctrl+Alt+A per una foto o Ctrl+Alt+Shift+A per una sequenza. Non occorre Alt+Tab.'),parent=self.root)
            return
        dlg=tk.Toplevel(self.root)
        dlg.title(tr('Catture rapide'))
        dlg.transient(self.root)
        dlg.grab_set()
        body=ttk.Frame(dlg,padding=16)
        body.pack(fill="both",expand=True)
        ttk.Label(body,text=tr('Catture della sessione'),style="Heading.TLabel").pack(anchor="w")
        captures=list(reversed(self.inbox.items))
        labels=[(f"{c['stamp']}" + '  •  ' + f"{c['profile']}" + '  •  ' + f"{len(c['frames'])}" + tr(' fotogrammi')) for c in captures]
        box=tk.Listbox(body,width=55,height=min(5,len(labels)),exportselection=False)
        box.pack(fill="x",pady=8)
        for label in labels: box.insert("end",label)
        box.selection_set(0)
        def review():
            sel=box.curselection()
            if not sel: return
            capture=captures[sel[0]]
            if capture["profile"]!=self.active or capture["area"]!=tuple(self.cfg["search"] or []):
                messagebox.showwarning(tr('Profilo'),tr("Torna al profilo e all'area originari della cattura."),parent=dlg)
                return
            dlg.destroy()
            self.review_quick_capture(capture)
        def clear():
            self.inbox.clear()
            self.update_inbox(tr('Catture eliminate.'))
            dlg.destroy()
        ttk.Button(body,text=tr('Apri cattura'),style="Accent.TButton",command=review).pack(fill="x")
        ttk.Button(body,text=tr('Elimina tutte le catture'),command=clear).pack(fill="x",pady=5)
        ttk.Button(body,text=tr('Chiudi'),command=dlg.destroy).pack(fill="x")
        box.bind("<Double-1>",lambda e:review())

    def review_quick_capture(self,capture):
        dlg=tk.Toplevel(self.root)
        dlg.title(tr('Ritaglia dalla cattura'))
        dlg.transient(self.root)
        dlg.grab_set()
        body=ttk.Frame(dlg,padding=14)
        body.pack(fill="both",expand=True)
        ax,ay,aw,ah=capture["area"]
        sw,sh=self.screen.dimensions()
        scale=2 if aw*2<=sw-90 and ah*2+330<=sh else 1
        ttk.Label(body,text=tr('Scegli un fotogramma, poi ritaglia il buff.'),style="Heading.TLabel").pack(anchor="w")
        ttk.Label(body,text=(tr('Area catturata: ') + f'{aw}' + ' × ' + f'{ah}' + ' px  |  X ' + f'{ax}' + ', Y ' + f'{ay}' + tr('  |  Visualizzazione ') + f'{scale}' + '×'),
                  style="Muted.TLabel").pack(anchor="w",pady=(0,5))
        canvas=make_capture_canvas(body,aw,ah,sw,sh,scale)
        index=tk.IntVar(value=0)
        frame_label=tk.StringVar()
        status=tk.StringVar(value=tr('Trascina sulla barra o correggi il riquadro giallo nell’anteprima.'))
        rect=[0,0,min(40,aw),min(40,ah)]
        values=[tk.StringVar(value=str(v)) for v in rect]
        start=[None]
        editing=[None]
        raw=[None]
        pointer_pos=[None]
        mapping=[None]
        precision_on=tk.BooleanVar(value=True)
        panels=ttk.Frame(body)
        focus_panel=ttk.Frame(panels)
        focus_panel.pack(side="left",anchor="n",padx=(0,12))
        ttk.Label(focus_panel,text=tr('Lente di precisione · 4×'),style="Heading.TLabel").pack(anchor="w")
        lens_info=tk.StringVar(value=tr('Muovi il cursore sulla barra'))
        ttk.Label(focus_panel,textvariable=lens_info,style="Muted.TLabel").pack(anchor="w")
        lens=tk.Canvas(focus_panel,width=148,height=148,bg="#111820",highlightthickness=0)
        lens.pack(anchor="w")
        detail_panel=ttk.Frame(panels)
        detail_panel.pack(side="left",anchor="n",fill="x",expand=True)
        ttk.Label(detail_panel,text=tr('Anteprima correggibile'),style="Heading.TLabel").pack(anchor="w")
        detail_info=tk.StringVar()
        ttk.Label(detail_panel,textvariable=detail_info,style="Muted.TLabel").pack(anchor="w")
        detail_height=260 if sh>=900 else 190
        preview=tk.Canvas(detail_panel,width=304,height=detail_height+4,bg="#111820",highlightthickness=0,cursor="crosshair",takefocus=True)
        preview.pack(anchor="w")
        def copy_zoom(widget,sx,sy,cw,ch,z):
            img=tk.PhotoImage(master=widget,width=cw*z,height=ch*z)
            img.tk.call(str(img),"copy",str(raw[0]),"-from",sx,sy,sx+cw,sy+ch,
                        "-to",0,0,"-zoom",z,z)
            widget.photo=img
            return img
        def guides(widget,sx,sy,cw,ch,z,handles=False):
            x,y,w,h=rect
            X,Y=(x-sx)*z,(y-sy)*z
            a,b=X+w*z,Y+h*z
            # The canvas clips the border naturally while a drag is in progress.
            widget.create_rectangle(X,Y,a,b,outline="#ffd166",width=2)
            if handles:
                for xx,yy in ((X,Y),(a,Y),(X,b),(a,b),((X+a)/2,Y),((X+a)/2,b),(X,(Y+b)/2),(a,(Y+b)/2)):
                    widget.create_rectangle(xx-2,yy-2,xx+2,yy+2,fill="#ffd166",outline="#111820")
        def draw_lens():
            lens.delete("all")
            if not precision_on.get():
                lens_info.set(tr('Lente disattivata (M)'))
                return
            if pointer_pos[0] is None or raw[0] is None:
                return
            x,y=pointer_pos[0]
            sx,sy,cw,ch,_,_,cx,cy=precision_geometry(x,y,aw,ah,side=37,scale=4)
            img=copy_zoom(lens,sx,sy,cw,ch,4)
            lens.create_image(0,0,image=img,anchor="nw")
            guides(lens,sx,sy,cw,ch,4)
            lens.create_line(0,cy,cw*4,cy,fill="#ffffff",dash=(3,3))
            lens.create_line(cx,0,cx,ch*4,fill="#ffffff",dash=(3,3))
            lens.create_rectangle(cx-2,cy-2,cx+2,cy+2,outline="#ffffff")
            lens_info.set(f"X {min(x,aw-1)}  Y {min(y,ah-1)}")
        def draw_preview():
            preview.delete("all")
            if raw[0] is None or not capture_crop_valid(rect,aw,ah):
                detail_info.set(tr('Ritaglio non valido: 12–100 px'))
                preview.create_text(8,8,anchor="nw",fill="#a3b6c4",text=tr('Disegna un rettangolo valido.'))
                mapping[0]=None
                return
            # Keep the mapping fixed while dragging so the cursor never jumps.
            m=editing[0][3] if editing[0] else capture_preview_geometry(rect,aw,ah,limit_w=300,limit_h=detail_height)
            mapping[0]=m
            sx,sy,cw,ch,z=m
            img=copy_zoom(preview,sx,sy,cw,ch,z)
            preview.create_image(0,0,image=img,anchor="nw")
            guides(preview,sx,sy,cw,ch,z,True)
            detail_info.set((f'{rect[2]}' + ' × ' + f'{rect[3]}' + ' px  |  ' + f'{z}' + tr('×  |  trascina bordi o interno')))
        def draw_rect():
            canvas.delete("crop")
            x,y,w,h=rect
            canvas.create_rectangle(x*scale,y*scale,(x+w)*scale,(y+h)*scale,outline="#ffd166",width=2,tags="crop")
            draw_preview()
            draw_lens()
        def set_rect(r):
            rect[:]=r
            for var,v in zip(values,r): var.set(str(v))
            draw_rect()
        def frame_at(n):
            n=int(float(n))
            index.set(n)
            start[0]=None
            editing[0]=None
            frame_label.set((tr('Fotogramma ') + f'{n + 1}' + '/' + f"{len(capture['frames'])}"))
            raw[0]=tk.PhotoImage(master=canvas,data=capture["frames"][n],format="PPM")
            pic=raw[0] if scale==1 else raw[0].zoom(scale)
            canvas.delete("all")
            canvas.create_image(0,0,anchor="nw",image=pic)
            canvas.image=pic
            draw_rect()
        def xy(e):
            return max(0,min(aw,int(canvas.canvasx(e.x)/scale))),max(0,min(ah,int(canvas.canvasy(e.y)/scale)))
        def hover(e):
            pointer_pos[0]=xy(e)
            draw_lens()
        def press(e):
            canvas.focus_set()
            start[0]=(xy(e),rect.copy())
            hover(e)
        def drag(e):
            pointer_pos[0]=xy(e)
            if start[0] is not None:
                r=rectangle(start[0][0],pointer_pos[0])
                # Keep the original selection until the newly drawn box is valid.
                if capture_crop_valid(r,aw,ah):
                    set_rect(r)
                else:
                    canvas.delete("crop")
                    x,y,w,h=r
                    canvas.create_rectangle(x*scale,y*scale,(x+w)*scale,(y+h)*scale,outline="#69d9ce",width=2,tags="crop")
                    draw_lens()
        def release(e):
            if start[0] is None: return
            original=start[0][1]
            r=rectangle(start[0][0],xy(e))
            start[0]=None
            set_rect(r if capture_crop_valid(r,aw,ah) else original)
        def preview_xy(e,m):
            sx,sy,cw,ch,z=m
            return sx+e.x//z,sy+e.y//z
        def preview_press(e):
            preview.focus_set()
            m=mapping[0]
            if m is None: return
            x,y=preview_xy(e,m)
            handle=capture_crop_handle(rect,x,y)
            if handle: editing[0]=(rect.copy(),(x,y),handle,m)
        def preview_drag(e):
            if editing[0] is None: return
            original,(x,y),handle,m=editing[0]
            px,py=preview_xy(e,m)
            r=adjust_rectangle(original,px-x,py-y,handle,[0,0,aw,ah])
            if capture_crop_valid(r,aw,ah): set_rect(r)
        def preview_release(e):
            preview_drag(e)
            editing[0]=None
            draw_rect()
        def nudge(e):
            if not capture_crop_valid(rect,aw,ah): return "break"
            step=5 if e.state&1 else 1
            dx,dy={"Left":(-step,0),"Right":(step,0),"Up":(0,-step),"Down":(0,step)}[e.keysym]
            set_rect(adjust_rectangle(rect,dx,dy,"move",[0,0,aw,ah]))
            return "break"
        def toggle_precision(_e=None):
            precision_on.set(not precision_on.get())
            draw_lens()
        canvas.bind("<Motion>",hover)
        canvas.bind("<ButtonPress-1>",press)
        canvas.bind("<B1-Motion>",drag)
        canvas.bind("<ButtonRelease-1>",release)
        preview.bind("<ButtonPress-1>",preview_press)
        preview.bind("<B1-Motion>",preview_drag)
        preview.bind("<ButtonRelease-1>",preview_release)
        for widget in (canvas,preview):
            for key in ("Left","Right","Up","Down"):
                widget.bind(f"<{key}>",nudge)
            widget.bind("<KeyPress-m>",toggle_precision)
            widget.bind("<KeyPress-M>",toggle_precision)
        row=ttk.Frame(body)
        row.pack(fill="x",pady=4)
        ttk.Button(row,text="◀",command=lambda:frame_at(max(0,index.get()-1))).pack(side="left")
        slider=tk.Scale(row,from_=0,to=len(capture["frames"])-1,orient="horizontal",showvalue=False,variable=index,command=frame_at)
        slider.pack(side="left",fill="x",expand=True)
        ttk.Button(row,text="▶",command=lambda:frame_at(min(len(capture["frames"])-1,index.get()+1))).pack(side="left")
        ttk.Label(row,textvariable=frame_label).pack(side="left",padx=8)
        row=ttk.Frame(body)
        row.pack(fill="x",pady=5)
        def numeric():
            try:
                r=[int(v.get()) for v in values]
                captured_icon(capture,index.get(),r)
                set_rect(r)
                return True
            except ValueError as err:
                status.set(str(err))
                return False
        for label,var in zip(("X","Y","L","H"),values):
            ttk.Label(row,text=label).pack(side="left",padx=(5,2))
            entry=ttk.Entry(row,textvariable=var,width=5)
            entry.pack(side="left")
            entry.bind("<Return>",lambda e:numeric())
        ttk.Button(row,text=tr('Applica pixel'),command=numeric).pack(side="left",padx=5)
        ttk.Checkbutton(row,text=tr('Lente (M)'),variable=precision_on,command=draw_lens).pack(side="left",padx=5)
        panels.pack(fill="x",pady=3)
        ttk.Label(body,text=tr('Frecce: 1 px  •  Shift + frecce: 5 px  •  trascina sulla barra per un nuovo ritaglio'),
                  style="Muted.TLabel",wraplength=680).pack(anchor="w",pady=(0,5))
        names=[self.slot_name(i) for i in range(len(self.cfg["sources"]))]
        slot=ttk.Combobox(body,state="readonly",values=[f"{i+1}. {n}" for i,n in enumerate(names)])
        if names: slot.current(0)
        def match_size():
            i=slot.current()
            if i>=0:
                w,h=self.cfg["sources"][i][2:]
                set_rect([min(rect[0],aw-w),min(rect[1],ah-h),w,h])
        row=ttk.Frame(body)
        row.pack(fill="x")
        def commit(variant=False):
            if not numeric(): return
            try:
                region,ref=captured_icon(capture,index.get(),rect)
                if self.active!=capture["profile"] or tuple(self.cfg["search"] or [])!=capture["area"]:
                    raise ValueError(tr('Profilo o area modificati.'))
                if variant:
                    i=slot.current()
                    if i<0 or region[2:]!=self.cfg["sources"][i][2:]:
                        raise ValueError(tr('Usa le dimensioni originali per una variante.'))
                    add_captured_variant(self.cfg,i,ref)
                    msg=tr('Variante salvata. Le varianti si usano in modalità Standard.')
                else:
                    append_tracked(self.cfg,[region],[ref])
                    slot.configure(values=[f"{i+1}. {self.slot_name(i)}" for i in range(len(self.cfg["sources"]))])
                    slot.current(len(self.cfg["sources"])-1)
                    msg=tr('Buff aggiunto al profilo. Imposta nome e modalità con Modifica.')
                show=self.visible
                self.hide()
                self.save()
                self.update_status()
                if show: self.show()
                status.set(msg)
            except ValueError as err:
                status.set(str(err))
        ttk.Button(row,text=tr('+ Nuovo buff'),style="Accent.TButton",command=commit).pack(side="left")
        ttk.Button(row,text=tr('Dimensioni del buff scelto'),command=match_size).pack(side="left",padx=5)
        slot.pack(fill="x",pady=5)
        ttk.Button(body,text=tr('Aggiungi variante al buff scelto'),command=lambda:commit(True)).pack(fill="x")
        ttk.Label(body,textvariable=status,wraplength=650,foreground="#69d9ce").pack(anchor="w",pady=5)
        ttk.Button(body,text=tr('Fine'),command=dlg.destroy).pack(anchor="e")
        frame_at(0)

    def export_profile(self):
        if self.selecting or self.recording: return
        self.save()
        path=filedialog.asksaveasfilename(parent=self.root,defaultextension=".json",
                                          filetypes=[(tr('Profilo Lente Buff'),"*.json")],
                                          initialfile="LenteBuff_profilo.json")
        if not path: return
        try:
            Path(path).write_text(json.dumps(profile_export(self.active,self.cfg),ensure_ascii=False,indent=2),encoding="utf-8")
            self.status.set(tr('Profilo esportato (incluse immagini delle icone).'))
        except (OSError,ValueError) as err:
            messagebox.showerror(tr('Esporta'),str(err),parent=self.root)

    def import_profile(self):
        if self.selecting or self.recording: return
        path=filedialog.askopenfilename(parent=self.root,filetypes=[(tr('Profilo Lente Buff'),"*.json")])
        if not path: return
        try:
            file=Path(path)
            if file.stat().st_size>8*1024*1024:
                raise ValueError(tr('File troppo grande.'))
            name,cfg=profile_import(json.loads(file.read_text(encoding="utf-8")))
        except (OSError,ValueError,TypeError) as err:
            messagebox.showerror(tr('Importa'),str(err),parent=self.root)
            return
        original=name
        i=2
        while name in self.profiles:
            name=f"{original[:52]} ({i})"
            i+=1
        self.save()
        self.profiles[name]=cfg
        self.profile_box.configure(values=list(self.profiles))
        self.activate_profile(name)
        self.status.set(tr("Profilo importato. Controlla risoluzione e area buff prima dell'uso."))

    def begin_selection(self, tracking=False, adding=False, rearea=False, reslot=None):
        if self.selecting or self.recording:
            return
        if rearea and not self.cfg["search"]:
            messagebox.showinfo(tr('Area buff'),tr('Prima impara le icone.'),parent=self.root)
            return
        if reslot is not None and tracking and not self.valid_sources():
            messagebox.showinfo(tr('Modifica ritaglio'),tr("Controlla prima l'area buff per questa risoluzione."),parent=self.root)
            return
        if adding:
            sw,sh=self.screen.dimensions()
            if not self.cfg["search"] or not inside(self.cfg["search"],[0,0,sw,sh]):
                messagebox.showinfo(tr('Aggiungi buff'),tr("Prima impara le icone e l'intera area dei buff."),parent=self.root)
                return
            if len(self.cfg["sources"])>=MAX_TRACKED:
                messagebox.showinfo(tr('Aggiungi buff'),(tr('Limite di ') + f'{MAX_TRACKED}' + tr(' buff. Rimuovine uno prima.')),parent=self.root)
                return
        self.selecting = True
        self.training = tracking
        self.adding = adding
        self.rearea = rearea
        self.reslot = reslot
        self.selection_was_visible = self.visible
        self.hide()
        self.root.iconify()
        self.status.set(tr('Selezione in corso...'))
        self.selection_timer = self.root.after(3000, self.open_selector)

    def open_selector(self):
        self.selection_timer = None
        try:
            w, h = self.screen.dimensions()
            snapshot = self.screen.capture([0, 0, w, h])
            self.selector = tk.Toplevel(self.root)
            self.selector.overrideredirect(True)
            self.selector.attributes("-topmost", True)
            self.selector.geometry(f"{w}x{h}+0+0")
            canvas = tk.Canvas(self.selector, cursor="crosshair", highlightthickness=0)
            canvas.pack(fill="both", expand=True)
            pic = tk.PhotoImage(data=snapshot, format="PPM")
            canvas.create_image(0, 0, image=pic, anchor="nw")
            canvas.snapshot = pic
            canvas.create_rectangle(0, 0, w, 44, fill="#15222f", outline="")
            banner = canvas.create_text(w//2, 22, text="",
                               font=("Segoe UI", 13, "bold"), fill="white")
            start = []
            rect = [None]
            selected = []
            marks = []
            area = list(self.cfg["search"]) if self.adding or self.rearea or (self.reslot is not None and self.training) else []
            area_mark = []
            existing = len(self.cfg["sources"]) if self.adding else 0
            max_icons = 1 if self.reslot is not None else (MAX_TRACKED-existing) if self.training else MAX_SOURCES
            if area:
                x,y,rw,rh=area
                area_mark.append(canvas.create_rectangle(x,y,x+rw,y+rh,outline="#ffd166",dash=(4,4),width=2))
            precision_on=[True]
            precision_pos=[None]
            preview_map=[None]
            preview_panel=[None]
            # Coordinate fields set a reusable exact size for newly drawn icon boxes.
            fixed_size=[None]
            def precision(e=None):
                if e is not None:
                    precision_pos[:]=[(e.x,e.y)]
                canvas.delete("precision")
                preview_map[0]=None
                preview_panel[0]=None
                if not precision_on[0]:
                    return
                if not start and active[0] is not None and active[0]>=0:
                    r=box_for(active[0])
                    show_selected_preview(r)
                    return
                if precision_pos[0] is None:
                    return
                x,y=precision_pos[0]
                sx,sy,cw,ch,px,py,cx,cy=precision_geometry(x,y,w,h)
                scale=4
                pw,ph=cw*scale,ch*scale
                # Copy only the tiny part of the frozen screenshot, never
                # a screenshot of the preview itself.
                try:
                    zoomed=tk.PhotoImage(master=canvas,width=pw,height=ph)
                    zoomed.tk.call(str(zoomed),"copy",str(pic),"-from",sx,sy,sx+cw,sy+ch,
                                   "-to",0,0,"-zoom",scale,scale)
                    canvas.precision_photo=zoomed
                except tk.TclError:
                    return
                tag="precision"
                canvas.create_rectangle(px,py,px+pw+4,py+ph+26,fill="#15222f",outline="#55f2db",tags=tag)
                ox,oy=px+2,py+24
                label=f"4x  |  {x}, {y}"
                focus_box=None
                if start:
                    focus_box=drawn_rectangle(type("Pointer",(),{"x":x,"y":y})())
                elif active[0] is not None and (active[0]!=-1 or area):
                    focus_box=box_for(active[0])
                if focus_box:
                    label+=f"  |  {focus_box[2]}×{focus_box[3]}"
                canvas.create_text(px+5,py+12,anchor="w",fill="white",text=label,font=("Segoe UI",8),tags=tag)
                canvas.create_image(ox,oy,image=zoomed,anchor="nw",tags=tag)
                # Crosshair marks the original pixel; guides show the actual
                # selection edges, clipped to the magnified viewport.
                if focus_box:
                    a,b,rw,rh=focus_box
                    for xx in (a,a+rw):
                        if sx<=xx<=sx+cw:
                            X=ox+(xx-sx)*scale
                            y0=max(sy,b);y1=min(sy+ch,b+rh)
                            if y1>=y0:
                                canvas.create_line(X,oy+(y0-sy)*scale,X,oy+(y1-sy)*scale,fill="#55f2db",tags=tag)
                    for yy in (b,b+rh):
                        if sy<=yy<=sy+ch:
                            Y=oy+(yy-sy)*scale
                            x0=max(sx,a);x1=min(sx+cw,a+rw)
                            if x1>=x0:
                                canvas.create_line(ox+(x0-sx)*scale,Y,ox+(x1-sx)*scale,Y,fill="#55f2db",tags=tag)
                X,Y=ox+cx,oy+cy
                canvas.create_rectangle(X-2,Y-2,X+2,Y+2,outline="#ffffff",tags=tag)
                for x0,y0,x1,y1 in ((ox,Y,X-5,Y),(X+5,Y,ox+pw,Y),(X,oy,X,Y-5),(X,Y+5,X,oy+ph)):
                    canvas.create_line(x0,y0,x1,y1,fill="#ffffff",dash=(3,3),tags=tag)
            def show_selected_preview(r):
                # Full selected icon plus surrounding pixels. Stable panel at top,
                # away from the active region, so 1px changes are visible.
                x,y,rw,rh=r
                scale=max(1,min(6, min(440,w//2-20)//max(1,rw+12),
                                min(360,h//2-70)//max(1,rh+12)))
                sx,sy=max(0,x-6),max(0,y-6)
                ex,ey=min(w,x+rw+6),min(h,y+rh+6)
                cw,ch=ex-sx,ey-sy
                pw,ph=cw*scale,ch*scale
                panel_w=max(pw+16, min(430,w-16))
                px=8 if x+rw/2>w/2 else max(8,w-panel_w-8)
                py=52 if y>h/2 else max(52,h-ph-78)
                ox,oy=px+8,py+42
                try:
                    zoomed=tk.PhotoImage(master=canvas,width=pw,height=ph)
                    zoomed.tk.call(str(zoomed),"copy",str(pic),"-from",sx,sy,ex,ey,
                                   "-to",0,0,"-zoom",scale,scale)
                    canvas.precision_photo=zoomed
                except tk.TclError:
                    return
                tag="precision"
                canvas.create_rectangle(px,py,px+panel_w,oy+ph+8,fill="#15222f",outline="#ffd166",tags=tag)
                canvas.create_text(px+8,py+5,anchor="nw",fill="#fff",
                    text=(tr('Icona ') + f'{(self.reslot + 1 if self.reslot is not None else existing + active[0] + 1)}' + '  |  ' + f'{rw}' + ' × ' + f'{rh}' + ' px  |  X ' + f'{x}' + '  Y ' + f'{y}'),
                    font=("Segoe UI",10,"bold"),tags=tag)
                canvas.create_text(px+8,py+22,anchor="nw",fill="#ffd166",
                    text=(f'{scale}' + tr('× • Frecce: sposta • P: dimensioni • N: nuova')),
                    font=("Segoe UI",9),tags=tag)
                canvas.create_image(ox,oy,image=zoomed,anchor="nw",tags=tag)
                X,Y=ox+(x-sx)*scale,oy+(y-sy)*scale
                canvas.create_rectangle(X,Y,X+rw*scale,Y+rh*scale,outline="#ffd166",width=2,tags=tag)
                preview_map[0]=(ox,oy,sx,sy,scale,pw,ph)
                preview_panel[0]=(px,py,px+panel_w,oy+ph+8)
            def toggle_precision(_event=None):
                precision_on[0]=not precision_on[0]
                precision()
            active=[-1 if self.rearea else None]
            editing=[None]
            def box_for(idx):
                return area if idx==-1 else selected[idx]
            def redraw():
                canvas.delete("handles")
                if area:
                    x,y,rw,rh=area
                    if not area_mark:
                        area_mark.append(canvas.create_rectangle(x,y,x+rw,y+rh,outline="#ffd166",dash=(4,4),width=2))
                    canvas.coords(area_mark[0],x,y,x+rw,y+rh)
                for i,(r,mark) in enumerate(zip(selected,marks)):
                    x,y,rw,rh=r
                    canvas.coords(mark[0],x,y,x+rw,y+rh)
                    canvas.coords(mark[1],x+4,max(48,y-3))
                    canvas.itemconfigure(mark[0],outline="#ffd166" if i==active[0] else "#55f2db")
                idx=active[0]
                if idx is not None and (idx!=-1 or area):
                    x,y,rw,rh=box_for(idx)
                    for X,Y in ((x,y),(x+rw,y),(x,y+rh),(x+rw,y+rh),(x+rw//2,y),(x+rw//2,y+rh),(x,y+rh//2),(x+rw,y+rh//2)):
                        canvas.create_rectangle(X-2,Y-2,X+2,Y+2,fill="#ffd166",outline="#121820",tags="handles")
            def valid_box(r,idx):
                if idx==-1:
                    return (20<=r[2]<=MAX_SEARCH_W and 20<=r[3]<=MAX_SEARCH_H and
                            all(inside(other,r) for other in selected) and
                            (not self.rearea or all(other[2]<=r[2] and other[3]<=r[3] for other in self.cfg["sources"])))
                return (inside(r,[0,0,w,h]) and 12<=r[2]<= (100 if self.training else 1000) and
                        12<=r[3]<= (100 if self.training else 500) and
                        (not self.training or inside(r,area)) and
                        not any(j!=idx and intersects(r,other) for j,other in enumerate(selected)))
            def banner_update(note=""):
                if self.reslot is not None:
                    msg=tr('Modifica un solo buff • INVIO salva • ESC annulla')
                elif self.rearea:
                    msg=tr('Modifica area gialla • trascina/ridimensiona • INVIO salva • ESC annulla')
                elif self.training and not area:
                    msg=tr("1. Disegna l'intera area dei buff • ESC annulla")
                else:
                    msg=(f'{existing + len(selected)}' + '/' + f'{existing + max_icons}' + tr(' • Disegna icone • trascina bordi/corpo • INVIO salva • ESC annulla'))
                size_note=(tr(' • Misura fissa ') + f'{fixed_size[0][0]}' + '×' + f'{fixed_size[0][1]}') if fixed_size[0] else ""
                canvas.itemconfigure(banner,text=note or (msg+tr(' • Frecce 1px / Shift 5px • P pixel • M lente • N nuova')+size_note))
            def hit_handle(r,e):
                x,y,rw,rh=r
                if not (x-2<=e.x<=x+rw+2 and y-2<=e.y<=y+rh+2): return None
                horiz="w" if abs(e.x-x)<=3 else "e" if abs(e.x-x-rw)<=3 else ""
                vert="n" if abs(e.y-y)<=3 else "s" if abs(e.y-y-rh)<=3 else ""
                return vert+horiz or "move"
            force_new=[False]
            def pointer(e, mapping=None):
                if mapping:
                    ox,oy,sx,sy,z,pw,ph=mapping
                    return type("Pointer",(),{"x":sx+(e.x-ox)//z,"y":sy+(e.y-oy)//z})()
                return e
            def down(e):
                canvas.focus_set()
                mapping=preview_map[0]
                if mapping:
                    ox,oy,sx,sy,z,pw,ph=mapping
                    if ox<=e.x<ox+pw and oy<=e.y<oy+ph:
                        pe=pointer(e,mapping)
                        idx=active[0]
                        handle=hit_handle(box_for(idx),pe)
                        if handle and not force_new[0]:
                            editing[0]=(idx,handle,list(box_for(idx)),pe.x,pe.y,mapping)
                            return
                        # Do not let a click in the preview start a new screen crop.
                        return
                if preview_panel[0]:
                    x0,y0,x1,y1=preview_panel[0]
                    if x0<=e.x<=x1 and y0<=e.y<=y1:
                        if y0+18<=e.y<=y0+40:
                            pixel_dimensions()
                        return
                if not force_new[0]:
                    indices=list(reversed(range(len(selected))))
                    if active[0]==-1 or self.rearea: indices.append(-1)
                    for idx in indices:
                        if idx==-1 and not area: continue
                        r=box_for(idx)
                        handle=hit_handle(r,e)
                        if handle:
                            active[0]=idx
                            editing[0]=(idx,handle,list(r),e.x,e.y,None)
                            redraw()
                            precision(e)
                            return
                replace=force_new[0]
                force_new[0]=False
                if self.reslot is not None and selected and replace:
                    # N permits replacement of the currently proposed crop.
                    for obj in marks.pop(): canvas.delete(obj)
                    selected.clear()
                    active[0]=None
                if not self.rearea and len(selected)>=max_icons:
                    banner_update(tr("Limite raggiunto: INVIO conferma, tasto destro rimuove l'ultima."))
                    return
                start[:]=[e.x,e.y]
                rect[0]=canvas.create_rectangle(e.x,e.y,e.x,e.y,outline="#55f2db",width=2)
                precision(e)
            def drawn_rectangle(e):
                r=rectangle(start,(min(w,max(0,e.x)),min(h,max(0,e.y))))
                if fixed_size[0] and not self.rearea and (not self.training or area):
                    fw,fh=fixed_size[0]
                    return [start[0] if e.x>=start[0] else start[0]-fw,
                            start[1] if e.y>=start[1] else start[1]-fh,fw,fh]
                return r
            def move(e):
                if editing[0]:
                    idx,handle,original,x,y,mapping=editing[0]
                    pe=pointer(e,mapping)
                    bounds=area if self.training and idx!=-1 else [0,0,w,h]
                    candidate=adjust_rectangle(original,pe.x-x,pe.y-y,handle,bounds)
                    if valid_box(candidate,idx):
                        box_for(idx)[:]=candidate
                        redraw()
                elif start and rect[0]:
                    r=drawn_rectangle(e)
                    canvas.coords(rect[0],r[0],r[1],r[0]+r[2],r[1]+r[3])
                precision(e)
            def up(e):
                if editing[0]:
                    move(e)
                    editing[0]=None
                    return
                if not start or not rect[0]: return
                r=drawn_rectangle(e)
                start.clear()
                if self.rearea or (self.training and not area):
                    if valid_box(r,-1):
                        area[:]=r
                        active[0]=-1 if self.rearea else None
                        canvas.delete(rect[0])
                        redraw()
                        banner_update()
                    else:
                        canvas.delete(rect[0])
                        banner_update(tr('Area non valida: minimo 20×20, massimo 1100×240 pixel.'))
                elif valid_box(r,len(selected)):
                    selected.append(r)
                    x,y,rw,rh=r
                    tag=canvas.create_text(x+4,max(48,y-3),text=str(existing+len(selected)),
                                           fill="#55f2db",anchor="sw",font=("Segoe UI",12,"bold"))
                    marks.append((rect[0],tag))
                    active[0]=len(selected)-1
                    redraw()
                    banner_update()
                else:
                    canvas.delete(rect[0])
                    banner_update(tr('Zona non valida o sovrapposta.'))
                rect[0]=None
                precision(e)
            def nudge(e):
                idx=active[0]
                if idx is None or (idx==-1 and not area): return
                step=5 if e.state&1 else 1
                dx,dy={"Left":(-step,0),"Right":(step,0),"Up":(0,-step),"Down":(0,step)}[e.keysym]
                bounds=area if self.training and idx!=-1 else [0,0,w,h]
                candidate=adjust_rectangle(box_for(idx),dx,dy,"move",bounds)
                if valid_box(candidate,idx):
                    box_for(idx)[:]=candidate
                    redraw()
                    precision()
                return "break"
            def pixel_dimensions(_e=None):
                idx=active[0]
                is_icon=idx is not None and idx>=0
                source=box_for(idx) if is_icon else None
                if self.rearea or (self.training and not area):
                    banner_update(tr("Prima seleziona un'icona, non l'area generale."))
                    return
                dlg=tk.Toplevel(self.selector)
                dlg.title(tr('Dimensioni esatte (pixel)'))
                dlg.attributes("-topmost",True)
                dlg.resizable(False,False)
                frm=ttk.Frame(dlg,padding=14)
                frm.pack(fill="both",expand=True)
                fallback=tuple(self.cfg["sources"][0][2:]) if self.adding and self.cfg["sources"] else (40,40)
                initial=source if source else [0,0,*(fixed_size[0] or fallback)]
                vars=[tk.StringVar(value=str(v)) for v in initial]
                for i,label in enumerate(("X","Y",tr('Larghezza'),tr('Altezza'))):
                    if i<2 and not is_icon: continue
                    ttk.Label(frm,text=label).grid(row=i,column=0,sticky="w",padx=4,pady=4)
                    ttk.Entry(frm,textvariable=vars[i],width=9).grid(row=i,column=1,padx=4,pady=4)
                repeat=tk.BooleanVar(value=bool(fixed_size[0]) or not is_icon)
                ttk.Checkbutton(frm,text=tr('Usa queste dimensioni per i prossimi ritagli'),variable=repeat).grid(row=4,column=0,columnspan=2,sticky="w")
                info=tk.StringVar()
                ttk.Label(frm,textvariable=info,foreground="#f2ae91",wraplength=300).grid(row=5,column=0,columnspan=2)
                def close():
                    dlg.destroy()
                    self.selector.grab_set()
                    canvas.focus_set()
                    self.selector.focus_force()
                    precision()
                def apply():
                    try:
                        vals=[int(v.get()) for v in vars]
                        if not (12<=vals[2]<=(100 if self.training else 1000) and 12<=vals[3]<=(100 if self.training else 500)):
                            raise ValueError()
                        if is_icon and (not inside(vals,[0,0,w,h]) or not valid_box(vals,idx)):
                            raise ValueError()
                    except ValueError:
                        info.set(tr('Dimensioni non valide, fuori area o sovrapposte.'))
                        return
                    if is_icon: source[:]=vals
                    fixed_size[0]=tuple(vals[2:]) if repeat.get() else None
                    redraw()
                    banner_update()
                    close()
                ttk.Button(frm,text=tr('Applica'),command=apply).grid(row=6,column=0,columnspan=2,sticky="ew",pady=4)
                ttk.Button(frm,text=tr('Annulla'),command=close).grid(row=7,column=0,columnspan=2,sticky="ew")
                dlg.protocol("WM_DELETE_WINDOW",close)
                dlg.bind("<Escape>",lambda e:close())
                dlg.grab_set()
                dlg.focus_force()
            def select_area(_e=None):
                if area and not self.adding and self.reslot is None:
                    active[0]=-1
                    redraw()
                    precision()
            def new_box(_e=None):
                active[0]=None
                force_new[0]=True
                redraw()
                precision()
            def undo(_e=None):
                if selected:
                    selected.pop()
                    for obj in marks.pop(): canvas.delete(obj)
                    active[0]=len(selected)-1 if selected else None
                elif area and not self.adding and not self.rearea and self.reslot is None:
                    area.clear()
                    canvas.delete(area_mark.pop())
                    active[0]=None
                redraw()
                banner_update()
                precision()
            def confirm(_e=None):
                if editing[0] or start: return
                if self.rearea:
                    try:
                        if not inside(area,[0,0,w,h]): raise ValueError(tr('Area fuori dallo schermo.'))
                        relocate_search(self.cfg,area)
                    except (ValueError,IndexError) as err:
                        banner_update(str(err))
                        return
                    self.finish_selection(True)
                    return
                if selected:
                    if self.reslot is not None:
                        try:
                            r=selected[0]
                            ref=None
                            if self.training:
                                x,y,rw,rh=r
                                ref=encode_icon(read_ppm(snapshot)[y:y+rh,x:x+rw])
                            replace_slot_crop(self.cfg,self.reslot,r,ref)
                        except ValueError as err:
                            banner_update(str(err))
                            return
                        self.finish_selection(True)
                        return
                    if self.training:
                        try:
                            pixels=read_ppm(snapshot)
                            refs=[]
                            for x,y,rw,rh in selected:
                                crop=pixels[y:y+rh,x:x+rw]
                                Template(crop)
                                refs.append(encode_icon(crop))
                        except ValueError as err:
                            banner_update(str(err))
                            return
                        if self.adding:
                            try:
                                append_tracked(self.cfg,selected,refs)
                            except ValueError as err:
                                banner_update(str(err))
                                return
                            self.finish_selection(True)
                            return
                        self.cfg["search"]=list(area)
                        self.cfg["templates"]=refs
                        self.fps.set(5)
                    else:
                        self.cfg["search"]=None
                        self.cfg["templates"]=[]
                    self.cfg["sources"] = selected
                    self.cfg["variants"]=[[] for _ in selected]
                    self.cfg["modes"]=["Standard" for _ in selected]
                    self.cfg["slot_options"]=[slot_settings() for _ in selected]
                    self.cfg["free_positions"]=[]
                    self.finish_selection(True)
                else:
                    banner_update(tr("Seleziona almeno un'icona prima di confermare."))
            canvas.bind("<Motion>",precision)
            canvas.bind("<ButtonPress-1>", down)
            canvas.bind("<B1-Motion>", move)
            canvas.bind("<ButtonRelease-1>", up)
            canvas.bind("<Button-3>", undo)
            self.selector.bind("<KeyPress-m>",toggle_precision)
            self.selector.bind("<KeyPress-M>",toggle_precision)
            for key in ("Left","Right","Up","Down"):
                self.selector.bind(f"<{key}>",nudge)
            self.selector.bind("<KeyPress-p>",pixel_dimensions)
            self.selector.bind("<KeyPress-P>",pixel_dimensions)
            self.selector.bind("<KeyPress-a>",select_area)
            self.selector.bind("<KeyPress-n>",new_box)
            self.selector.bind("<BackSpace>", undo)
            self.selector.bind("<Return>", confirm)
            self.selector.bind("<Escape>", lambda e: self.finish_selection(False))
            if self.reslot is not None:
                idx=self.reslot
                initial=None
                if self.training:
                    try:
                        ax,ay,aw,ah=area
                        rgb=read_ppm(snapshot)[ay:ay+ah,ax:ax+aw]
                        match=match_icons(rgb,self.build_matcher())[idx]
                        if match:
                            mx,my,mw,mh=match
                            initial=[ax+mx,ay+my,mw,mh]
                    except (ValueError,IndexError):
                        pass
                else:
                    initial=list(self.cfg["sources"][idx])
                if initial and valid_box(initial,0):
                    selected.append(initial)
                    x,y,rw,rh=initial
                    marks.append((canvas.create_rectangle(x,y,x+rw,y+rh,outline="#ffd166",width=2),
                                  canvas.create_text(x+4,max(48,y-3),text=str(idx+1),fill="#55f2db",anchor="sw")))
                    active[0]=0
            redraw()
            banner_update()
            precision()
            self.selector.lift()
            self.selector.focus_force()
            canvas.focus_set()
            self.selector.grab_set()
        except (OSError, tk.TclError) as err:
            self.finish_selection(False)
            messagebox.showerror(tr('Cattura'), str(err), parent=self.root)

    def finish_selection(self, accepted):
        if self.selector:
            self.selector.destroy()
            self.selector = None
        self.selecting = False
        self.root.deiconify()
        self.root.lift()
        if accepted:
            self.update_status()
            self.save()
            self.show()
        else:
            self.status.set(tr('Selezione annullata. Profilo invariato.'))
            if self.selection_was_visible:
                self.show()
        self.adding=False
        self.rearea=False
        self.reslot=None

    def choose_remove_slot(self):
        if self.selecting or self.recording:
            return
        if not self.cfg["search"] or not self.cfg["sources"]:
            messagebox.showinfo(tr('Rimuovi buff'),tr('Nessun buff appreso da rimuovere.'),parent=self.root)
            return
        dlg=tk.Toplevel(self.root)
        dlg.title(tr('Rimuovi buff'))
        dlg.transient(self.root)
        dlg.grab_set()
        body=ttk.Frame(dlg,padding=14)
        body.pack(fill="both",expand=True)
        ttk.Label(body,text=tr("Rimuovi solo il buff selezionato. L'area e gli altri buff rimangono."),wraplength=390).pack(anchor="w",pady=(0,8))
        photos=[]
        choice=tk.IntVar(value=0)
        for i,(r,ref) in enumerate(zip(self.cfg["sources"],self.cfg["templates"])):
            row=ttk.Frame(body)
            row.pack(fill="x",pady=3)
            photo=tk.PhotoImage(data=write_ppm(decode_icon(ref,r[2],r[3])),format="PPM")
            photos.append(preview_photo(photo))
            ttk.Radiobutton(row,variable=choice,value=i).pack(side="left")
            ttk.Label(row,image=photos[-1]).pack(side="left",padx=4)
            ttk.Label(row,text=f"{self.slot_name(i)} • {self.cfg['modes'][i]}").pack(side="left")
        dlg.photos=photos
        def apply():
            i=choice.get()
            if not messagebox.askyesno(tr('Rimuovi buff'),(tr('Rimuovere ') + f'{self.slot_name(i)}' + tr(' da questo profilo?')),parent=dlg):
                return
            was_visible=self.visible
            self.hide()
            remove_tracked(self.cfg,i)
            self.save()
            dlg.destroy()
            self.update_status()
            if was_visible and self.cfg["sources"]:
                self.show()
        ttk.Button(body,text=tr('Rimuovi selezionato'),command=apply).pack(fill="x",pady=(8,3))
        ttk.Button(body,text=tr('Annulla'),command=dlg.destroy).pack(fill="x")


    def slot_name(self,i):
        return self.cfg["slot_options"][i]["name"] or (tr('Icona ') + f'{i + 1}')

    def choose_modes(self,selected=None):
        if self.selecting or self.recording:
            return
        if not self.cfg["sources"]:
            messagebox.showinfo(tr('Impostazioni'), tr('Prima seleziona almeno un buff.'),parent=self.root)
            return
        dlg=tk.Toplevel(self.root)
        dlg.title(tr('Impostazioni per buff'))
        dlg.transient(self.root)
        dlg.grab_set()
        body=ttk.Frame(dlg,padding=14)
        body.pack(fill="both",expand=True)
        tracking=bool(self.cfg["search"])
        ttk.Label(body,text=tr('Globale = usa lo zoom principale. Sblocca la lente per vedere e spostare anche i buff inattivi.\nAnimato per i buff con timer; Tollerante solo se necessario.'),wraplength=730).grid(row=0,column=0,columnspan=7,sticky="w",pady=(0,8))
        photos=[]
        variables={}
        for j,label in enumerate((tr('Icona'),tr('Nome'),"Zoom",tr('Modalità'),tr('Nascondi se assente'),tr('Avviso attivazione'),tr('Ritaglio'))):
            ttk.Label(body,text=label,font=("Segoe UI",10,"bold")).grid(row=1,column=j,sticky="w",padx=4)
        indices=list(range(len(self.cfg["sources"]))) if selected is None else [selected]
        for j,i in enumerate(indices):
            r=self.cfg["sources"][i]
            line=j+2
            if tracking:
                photo=tk.PhotoImage(data=write_ppm(decode_icon(self.cfg["templates"][i],r[2],r[3])),format="PPM")
                photos.append(preview_photo(photo))
                ttk.Label(body,image=photos[-1]).grid(row=line,column=0,padx=4,pady=2)
            else:
                ttk.Label(body,text=str(i+1)).grid(row=line,column=0,padx=4)
            opt=self.cfg["slot_options"][i]
            name=tk.StringVar(value=opt["name"])
            zoom=tk.StringVar(value=tr('Globale') if opt["zoom"] is None else f'{opt["zoom"]:g}')
            mode=tk.StringVar(value=tr(self.cfg["modes"][i]))
            hide=tk.BooleanVar(value=opt["hide"])
            alert=tk.BooleanVar(value=opt["alert"])
            variables[i]=(name,zoom,mode,hide,alert)
            ttk.Entry(body,textvariable=name,width=22).grid(row=line,column=1,padx=4,sticky="ew")
            ttk.Combobox(body,textvariable=zoom,values=(tr('Globale'),)+tuple(str(z) for z in ZOOMS),state="readonly",width=8).grid(row=line,column=2,padx=4)
            ttk.Combobox(body,textvariable=mode,values=tuple(tr(m) for m in MODES),state="readonly" if tracking else "disabled",width=19).grid(row=line,column=3,padx=4)
            ttk.Checkbutton(body,variable=hide,state="normal" if tracking else "disabled").grid(row=line,column=4)
            ttk.Checkbutton(body,variable=alert,state="normal" if tracking else "disabled").grid(row=line,column=5)
            actions=ttk.Frame(body)
            actions.grid(row=line,column=6,padx=4)
            if tracking:
                ttk.Button(actions,text=tr('Rifila'),command=lambda i=i:trim_crop(i)).pack(side="left")
            ttk.Button(actions,text=tr('Ri-acquisisci'),command=lambda i=i:edit_crop(i)).pack(side="left",padx=(4,0))
        dlg.photos=photos
        def apply(close=True):
            modes=list(self.cfg["modes"])
            options=list(self.cfg["slot_options"])
            for i,(name,zoom,mode,hide,alert) in variables.items():
                modes[i]=canonical_choice(mode.get(),MODES)
                options[i]=slot_settings({"name":name.get(),"zoom":None if zoom.get()==tr('Globale') else float(zoom.get()),"hide":hide.get(),"alert":alert.get()})
            try:
                if tracking:
                    for r,ref,mode in zip(self.cfg["sources"],self.cfg["templates"],modes):
                        if mode!="Standard":
                            AnimatedTemplate(decode_icon(ref,r[2],r[3]),mode=="Animato tollerante")
            except ValueError as err:
                messagebox.showerror(tr('Modalità'),str(err),parent=dlg)
                return False
            self.cfg["modes"]=modes
            self.cfg["slot_options"]=options
            self.save()
            if close:
                dlg.destroy()
                if self.visible:
                    self.hide()
                    self.show()
            return True
        def trim_crop(i):
            def commit(margins):
                # Validate the selected mode and all transformed images before
                # saving pending settings or replacing a source.
                candidate=json.loads(json.dumps(self.cfg))
                candidate["modes"][i]=canonical_choice(variables[i][2].get(),MODES)
                trim_slot_crop(candidate,i,margins)
                if not apply(False):
                    return False
                for field in ("sources","templates","variants"):
                    self.cfg[field][i]=candidate[field][i]
                self.save()
                return True
            def completed():
                dlg.destroy()
                if self.visible:
                    self.hide()
                    self.show()
                self.choose_modes(selected)
            self.open_saved_crop(dlg,i,commit,completed)
        def edit_crop(i):
            if tracking and not messagebox.askyesno(tr('Modifica ritaglio'),
                    tr('Mostra il buff in gioco. Verrà acquisito di nuovo solo questo ritaglio; eventuali immagini alternative saranno da riapprendere. Continuare?'),parent=dlg):
                return
            if not apply(False): return
            dlg.destroy()
            self.begin_selection(tracking,reslot=i)
        line=len(variables)+2
        ttk.Button(body,text=tr('Salva impostazioni'),command=apply).grid(row=line,column=0,columnspan=7,sticky="ew",pady=(10,3))
        ttk.Button(body,text=tr('Annulla'),command=dlg.destroy).grid(row=line+1,column=0,columnspan=7,sticky="ew")

    def open_saved_crop(self,parent,i,commit,completed):
        """Edit only pixels already present in the saved icon."""
        _,_,w,h=self.cfg["sources"][i]
        rgb=decode_icon(self.cfg["templates"][i],w,h)
        dlg=tk.Toplevel(parent)
        dlg.title((tr('Rifila — ') + f'{self.slot_name(i)}'))
        dlg.transient(parent)
        dlg.resizable(False,False)
        body=ttk.Frame(dlg,padding=14)
        body.pack(fill="both",expand=True)
        ttk.Label(body,text=tr("Rifila l'immagine già acquisita: nessuna nuova cattura."),
                  font=("Segoe UI",11,"bold")).pack(anchor="w")
        ttk.Label(body,text=tr('Trascina un bordo giallo oppure regola i margini in pixel. Mantieni la cornice del buff.\nPer aggiungere pixel mancanti occorre Ri-acquisisci.'),
                  wraplength=590).pack(anchor="w",pady=(4,10))
        sw,sh=self.screen.dimensions()
        scale=max(1,min(8,440//max(w,h),max(1,(sw-90)//max(w,1)),max(1,(sh-310)//max(h,1))))
        pad=10
        panel=tk.Canvas(body,width=w*scale+pad*2,height=h*scale+pad*2,
                        bg="#151b23",highlightthickness=0,cursor="crosshair")
        panel.pack()
        original=tk.PhotoImage(master=dlg,data=write_ppm(rgb),format="PPM")
        dlg.preview=original.zoom(scale)
        panel.create_image(pad,pad,image=dlg.preview,anchor="nw")
        row=ttk.Frame(body)
        row.pack(pady=(10,4))
        vals=[tk.StringVar(value="0") for _ in range(4)]
        names=(tr('Sinistra'),tr('Alto'),tr('Destra'),tr('Basso'))
        for j,(label,var) in enumerate(zip(names,vals)):
            ttk.Label(row,text=label).grid(row=0,column=j,padx=4)
            ttk.Spinbox(row,from_=0,to=(w if j%2==0 else h)-12,increment=1,
                        textvariable=var,width=7).grid(row=1,column=j,padx=4)
        notice=tk.StringVar()
        ttk.Label(body,textvariable=notice,wraplength=590).pack(anchor="w",pady=(2,6))
        buttons=ttk.Frame(body)
        buttons.pack(fill="x")
        dragging=[None]
        change_state=[False]
        def margins():
            res=[int(v.get()) for v in vals]
            if min(res)<0 or w-res[0]-res[2]<12 or h-res[1]-res[3]<12:
                raise ValueError(tr('Ritaglio non valido: almeno 12×12 pixel.'))
            return res
        def redraw(*_):
            if change_state[0]: return
            panel.delete("crop")
            try:
                l,t,r,b=margins()
            except ValueError:
                notice.set(tr('Valori non validi: almeno 12×12 pixel.'))
                save.configure(state="disabled")
                return
            X,Y=pad+l*scale,pad+t*scale
            R,B=pad+(w-r)*scale,pad+(h-b)*scale
            for box in ((pad,pad,pad+w*scale,Y),(pad,B,pad+w*scale,pad+h*scale),
                        (pad,Y,X,B),(R,Y,pad+w*scale,B)):
                if box[2]>box[0] and box[3]>box[1]:
                    panel.create_rectangle(*box,fill="#0b1017",stipple="gray50",outline="",tags="crop")
            panel.create_rectangle(X,Y,R,B,outline="#ffd166",width=2,tags="crop")
            for px,py in ((X,Y),(R,Y),(X,B),(R,B),((X+R)//2,Y),((X+R)//2,B),(X,(Y+B)//2),(R,(Y+B)//2)):
                panel.create_rectangle(px-3,py-3,px+3,py+3,fill="#ffd166",outline="#121820",tags="crop")
            notice.set((tr('Originale: ') + f'{w}' + ' × ' + f'{h}' + tr(' px  |  Nuovo: ') + f'{w - l - r}' + ' × ' + f'{h - t - b}' + tr(' px  |  Anteprima ') + f'{scale}' + '×'))
            save.configure(state="normal")
        def set_margins(m):
            change_state[0]=True
            for var,v in zip(vals,m): var.set(str(v))
            change_state[0]=False
            redraw()
        def down(e):
            try: l,t,r,b=margins()
            except ValueError: return
            X,Y=pad+l*scale,pad+t*scale
            R,B=pad+(w-r)*scale,pad+(h-b)*scale
            tol=max(5,scale)
            if not (X-tol<=e.x<=R+tol and Y-tol<=e.y<=B+tol):return
            hor=0 if abs(e.x-X)<=tol else 2 if abs(e.x-R)<=tol else None
            ver=1 if abs(e.y-Y)<=tol else 3 if abs(e.y-B)<=tol else None
            if hor is not None or ver is not None:
                dragging[0]=(hor,ver,[l,t,r,b],e.x,e.y)
        def motion(e):
            if dragging[0] is None:return
            hor,ver,old,x,y=dragging[0]
            m=old.copy()
            dx=round((e.x-x)/scale)
            dy=round((e.y-y)/scale)
            if hor is not None:
                opp=2-hor
                m[hor]=max(0,min(w-12-m[opp],old[hor]+(dx if hor==0 else -dx)))
            if ver is not None:
                opp=4-ver
                m[ver]=max(0,min(h-12-m[opp],old[ver]+(dy if ver==1 else -dy)))
            set_margins(m)
        def up(e):
            motion(e)
            dragging[0]=None
        panel.bind("<ButtonPress-1>",down)
        panel.bind("<B1-Motion>",motion)
        panel.bind("<ButtonRelease-1>",up)
        def cancel():
            dlg.destroy()
            parent.grab_set()
            parent.focus_force()
        def apply_trim():
            try:
                m=margins()
                if not any(m):
                    cancel()
                    return
                if not commit(m):
                    return
            except ValueError as err:
                notice.set(str(err))
                return
            dlg.destroy()
            completed()
        ttk.Button(buttons,text=tr('Azzera margini'),command=lambda:set_margins([0,0,0,0])).pack(side="left")
        ttk.Button(buttons,text=tr('Annulla'),command=cancel).pack(side="right")
        save=ttk.Button(buttons,text=tr('Salva ritaglio'),command=apply_trim)
        save.pack(side="right",padx=5)
        for var in vals:
            var.trace_add("write",redraw)
        dlg.protocol("WM_DELETE_WINDOW",cancel)
        dlg.bind("<Escape>",lambda e:cancel())
        dlg.grab_set()
        dlg.focus_force()
        redraw()

    def build_matcher(self):
        groups=[]
        for i,(r,base) in enumerate(zip(self.cfg["sources"],self.cfg["templates"])):
            mode=self.cfg["modes"][i]
            rgb=decode_icon(base,r[2],r[3])
            if mode=="Standard":
                groups.append([Template(decode_icon(ref,r[2],r[3]))
                              for ref in [base]+self.cfg["variants"][i]])
            else:
                # The original glyph is used without the potentially misleading
                # v0.4 animation variants. They are retained for Standard mode.
                groups.append([AnimatedTemplate(rgb,mode=="Animato tollerante")])
        return groups

    def choose_learning_slot(self):
        if self.selecting or self.recording:
            return
        if not self.cfg["search"] or not self.valid_sources():
            messagebox.showinfo(tr('Apprendimento'),tr('Prima registra almeno un buff con Impara icone e cerca automaticamente.'),parent=self.root)
            return
        dlg=tk.Toplevel(self.root)
        dlg.title(tr('Immagini di riferimento'))
        dlg.transient(self.root)
        dlg.grab_set()
        body=ttk.Frame(dlg,padding=14)
        body.pack(fill="both",expand=True)
        ttk.Label(body,text=tr('Quale buff vuoi migliorare?'),font=("Segoe UI",13,"bold")).pack(anchor="w")
        choice=tk.IntVar(value=0)
        photos=[]
        count_labels=[]
        for i,(r,ref) in enumerate(zip(self.cfg["sources"],self.cfg["templates"])):
            row=ttk.Frame(body)
            row.pack(fill="x",pady=3)
            photo=tk.PhotoImage(data=write_ppm(decode_icon(ref,r[2],r[3])),format="PPM")
            photo=preview_photo(photo)
            photos.append(photo)
            ttk.Radiobutton(row,variable=choice,value=i).pack(side="left")
            ttk.Label(row,image=photo).pack(side="left",padx=4)
            count=tk.StringVar(value=(f'{self.slot_name(i)}' + '  •  ' + f"{len(self.cfg['variants'][i])}" + tr(' varianti')))
            count_labels.append(count)
            ttk.Label(row,textvariable=count).pack(side="left")
        dlg.photos=photos
        def start():
            i=choice.get()
            dlg.destroy()
            self.start_learning_record(i)
        def reset():
            i=choice.get()
            if messagebox.askyesno(tr('Varianti'),tr('Eliminare le sole immagini aggiuntive di questa icona?'),parent=dlg):
                self.cfg["variants"][i]=[]
                self.save()
                count_labels[i].set((f'{self.slot_name(i)}' + tr('  •  0 varianti')))
                if self.visible:
                    self.hide()
                    self.show()
        ttk.Label(body,text=tr('Hai 3 secondi per tornare alla schermata, poi 15 secondi di registrazione.\nPotrai scegliere fino a 2 immagini extra dopo la cattura.'),wraplength=390).pack(anchor="w",pady=8)
        ttk.Button(body,text=tr('Registra'),command=start).pack(fill="x",pady=3)
        ttk.Button(body,text=tr('Elimina varianti di questa icona'),command=reset).pack(fill="x",pady=3)
        ttk.Button(body,text=tr('Annulla'),command=dlg.destroy).pack(fill="x")
        dlg.protocol("WM_DELETE_WINDOW",dlg.destroy)

    def start_learning_record(self,slot):
        self.was_visible_before_learning=self.visible
        self.hide()
        self.recording=True
        self.root.withdraw()
        area=list(self.cfg["search"])
        frames=[]
        # Bound memory even for the largest permitted selection.
        rate=min(RECORD_FPS,max(1,RECORD_MEMORY//(RECORD_SECONDS*area[2]*area[3]*3+1024)))
        def finish(error=None):
            self.record_timer=None
            self.recording=False
            self.root.deiconify()
            self.root.lift()
            if error or not frames:
                messagebox.showerror(tr('Registrazione'),error or tr('Nessun fotogramma acquisito.'),parent=self.root)
                if self.was_visible_before_learning:
                    self.show()
                return
            self.review_learning(slot,frames,rate)
        def start():
            started=time.perf_counter()
            def tick():
                if time.perf_counter()-started>=RECORD_SECONDS or len(frames)>=rate*RECORD_SECONDS:
                    finish()
                    return
                before=time.perf_counter()
                try:
                    frames.append(self.screen.capture(area))
                except OSError as err:
                    finish(str(err))
                    return
                elapsed=(time.perf_counter()-before)*1000
                self.record_timer=self.root.after(max(1,round(1000/rate-elapsed)),tick)
            tick()
        self.record_timer=self.root.after(3000,start)

    def review_learning(self,slot,frames,rate):
        r=self.cfg["sources"][slot]
        w,h=r[2:]
        aw,ah=self.cfg["search"][2:]
        scale=2 if 2*aw<=self.screen.dimensions()[0]-90 else 1
        dlg=tk.Toplevel(self.root)
        dlg.title(tr('Scegli fotogrammi del buff'))
        dlg.transient(self.root)
        dlg.grab_set()
        body=ttk.Frame(dlg,padding=12)
        body.pack(fill="both",expand=True)
        ttk.Label(body,text=(tr('Icona ') + f'{slot + 1}' + tr(': cerca i momenti in cui il simbolo cambia aspetto.')),font=("Segoe UI",12,"bold")).pack(anchor="w")
        refrow=ttk.Frame(body)
        refrow.pack(fill="x",pady=5)
        reference=tk.PhotoImage(data=write_ppm(decode_icon(self.cfg["templates"][slot],w,h)),format="PPM").zoom(2)
        ttk.Label(refrow,text=tr('Riferimento originale')).pack(side="left",padx=5)
        ttk.Label(refrow,image=reference).pack(side="left")
        dlg.reference=reference
        preview=ttk.Label(refrow,text=tr('Clicca al centro del buff nel fotogramma'))
        preview.pack(side="left",padx=12)
        canvas=tk.Canvas(body,width=aw*scale,height=ah*scale,bg="#111",highlightthickness=0,cursor="crosshair")
        canvas.pack()
        index=tk.IntVar(value=0)
        label=tk.StringVar()
        status=tk.StringVar(value=tr("Scorri i fotogrammi. Clicca al centro dell'icona e verifica il ritaglio."))
        picks=list(self.cfg["variants"][slot])
        chosen=[None]
        location=[None]
        saved_photos=[]
        selectionrow=ttk.Frame(body)
        selectionrow.pack(fill="x",pady=5)
        selected_widgets=[]
        def draw_picks():
            for child in selectionrow.winfo_children():
                child.destroy()
            saved_photos.clear()
            ttk.Label(selectionrow,text=(tr('Varianti ') + f'{len(picks)}' + '/' + f'{MAX_VARIANTS}' + ':')).pack(side="left")
            for j,pick in enumerate(picks):
                im=tk.PhotoImage(data=write_ppm(decode_icon(pick,w,h)),format="PPM").zoom(2)
                saved_photos.append(im)
                def remove(j=j):
                    picks.pop(j)
                    draw_picks()
                ttk.Button(selectionrow,image=im,command=remove).pack(side="left",padx=4)
            ttk.Label(selectionrow,text=tr('Clicca su una variante per rimuoverla.')).pack(side="left",padx=5)
        def draw_crop(x,y):
            x=max(0,min(aw-w,x))
            y=max(0,min(ah-h,y))
            location[0]=(x,y)
            rgb=read_ppm(frames[index.get()])[y:y+h,x:x+w]
            chosen[0]=encode_icon(rgb)
            canvas.delete("crop")
            canvas.create_rectangle(x*scale,y*scale,(x+w)*scale,(y+h)*scale,outline="#55f2db",width=2,tags="crop")
            im=tk.PhotoImage(data=write_ppm(rgb),format="PPM").zoom(2)
            preview.configure(image=im,text="")
            preview.image=im
        def frame_at(n):
            n=int(float(n))
            index.set(n)
            label.set((tr('Fotogramma ') + f'{n + 1}' + '/' + f'{len(frames)}'))
            im=tk.PhotoImage(data=frames[n],format="PPM")
            if scale==2:
                im=im.zoom(2)
            canvas.delete("all")
            canvas.create_image(0,0,image=im,anchor="nw")
            canvas.image=im
            location[0]=None
            chosen[0]=None
            preview.configure(image="",text=tr('Clicca al centro del buff'))
            preview.image=None
        def click(e):
            draw_crop(e.x//scale-w//2,e.y//scale-h//2)
        def nudge(dx,dy):
            if location[0] is not None:
                x,y=location[0]
                draw_crop(x+dx,y+dy)
        def add():
            if chosen[0] is None:
                status.set(tr('Clicca prima sul buff nel fotogramma.'))
                return
            if len(picks)>=MAX_VARIANTS:
                status.set(tr("Rimuovi una variante prima di aggiungerne un'altra."))
                return
            try:
                Template(decode_icon(chosen[0],w,h))
            except ValueError as err:
                status.set(str(err))
                return
            if chosen[0] in picks or chosen[0]==self.cfg["templates"][slot]:
                status.set(tr('Immagine già presente.'))
                return
            picks.append(chosen[0])
            draw_picks()
            status.set(tr('Variante aggiunta. Conferma con Salva quando hai terminato.'))
        def end(save):
            if save:
                self.cfg["variants"][slot]=picks
                self.save()
            dlg.destroy()
            frames.clear()
            self.update_status()
            if self.was_visible_before_learning:
                self.show()
        canvas.bind("<Button-1>",click)
        controls=ttk.Frame(body)
        controls.pack(fill="x",pady=4)
        ttk.Button(controls,text="◀",width=4,command=lambda:frame_at(max(0,index.get()-1))).pack(side="left")
        slider=tk.Scale(controls,from_=0,to=len(frames)-1,resolution=1,orient="horizontal",
                        showvalue=False,variable=index,command=frame_at)
        slider.pack(side="left",fill="x",expand=True)
        ttk.Button(controls,text="▶",width=4,command=lambda:frame_at(min(len(frames)-1,index.get()+1))).pack(side="left")
        ttk.Label(body,textvariable=label).pack()
        adjustments=ttk.Frame(body)
        adjustments.pack(fill="x")
        ttk.Label(adjustments,text=tr('Correggi ritaglio:')).pack(side="left")
        for text,dx,dy in (("←",-1,0),("→",1,0),("↑",0,-1),("↓",0,1)):
            ttk.Button(adjustments,text=text,width=3,command=lambda dx=dx,dy=dy:nudge(dx,dy)).pack(side="left")
        ttk.Button(adjustments,text=tr('Aggiungi variante'),command=add).pack(side="right")
        ttk.Label(body,textvariable=status,wraplength=max(400,aw*scale)).pack(anchor="w",pady=5)
        buttons=ttk.Frame(body)
        buttons.pack(fill="x")
        ttk.Button(buttons,text=tr('Annulla'),command=lambda:end(False)).pack(side="right",padx=5)
        ttk.Button(buttons,text=tr('Salva varianti'),command=lambda:end(True)).pack(side="right")
        dlg.protocol("WM_DELETE_WINDOW",lambda:end(False))
        draw_picks()
        frame_at(0)

    def changed(self, _event=None):
        was_visible=self.visible
        if was_visible:
            self.hide()
        self.save()
        if was_visible:
            self.show()

    def uses_slot_windows(self):
        return canonical_choice(self.layout.get(),("Orizzontale","Verticale","Libere"))=="Libere" or (bool(self.cfg["search"]) and
                any(opt["hide"] for opt in self.cfg["slot_options"]))

    def hide_missing(self,i):
        return bool(self.cfg["search"]) and self.lock.get() and self.cfg["slot_options"][i]["hide"]

    def set_slot_visible(self,i,visible):
        win,_=self.free_windows[i]
        if visible and i not in self.shown_slots:
            # Configure native click-through BEFORE mapping a combat overlay.
            if self.lock.get() and not self.screen.clickthrough(win,True):
                return False
            win.deiconify()
            if not self.screen.clickthrough(win,self.lock.get()):
                win.withdraw()
                return False
            win.lift()
            self.shown_slots.add(i)
        elif not visible and i in self.shown_slots:
            win.withdraw()
            self.shown_slots.discard(i)
        return True

    def ensure_free_windows(self):
        for win,canvas in self.free_windows:
            win.destroy()
        self.free_windows=[]
        self.shown_slots=set()
        for i in range(len(self.cfg["sources"])):
            win=tk.Toplevel(self.root)
            win.withdraw()
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            canvas=tk.Canvas(win,bg="#10141a",highlightthickness=0,bd=0)
            canvas.pack(fill="both",expand=True)
            if canonical_choice(self.layout.get(),("Orizzontale","Verticale","Libere"))=="Libere":
                canvas.bind("<ButtonPress-1>",lambda e,i=i:self.free_start(e,i))
                canvas.bind("<B1-Motion>",lambda e,i=i:self.free_move(e,i))
            else:
                canvas.bind("<ButtonPress-1>",self.drag_start)
                canvas.bind("<B1-Motion>",self.drag_move)
            canvas.bind("<ButtonRelease-1>",self.drag_end)
            self.free_windows.append((win,canvas))

    def place_free(self):
        sw,sh=self.screen.dimensions()
        zooms=effective_zooms(self.cfg,self.zoom.get())
        pos=self.cfg["free_positions"]
        x,y=self.cfg["position"]
        default_x,default_y=x,y
        row_h=0
        defaults=[]
        for r,z in zip(self.cfg["sources"],zooms):
            dw,dh=zoom_size(r[2],z)+4,zoom_size(r[3],z)+4
            if default_x+dw>sw and default_x!=x:
                default_x=x
                default_y+=row_h+4
                row_h=0
            defaults.append([default_x,default_y])
            default_x+=dw+2
            row_h=max(row_h,dh)
        while len(pos)<len(self.cfg["sources"]):
            pos.append(defaults[len(pos)])
        self.tiles=[]
        self.slot_rects=[]
        for i,(src,(win,canvas)) in enumerate(zip(self.cfg["sources"],self.free_windows)):
            z=zooms[i]
            w,h=zoom_size(src[2],z),zoom_size(src[3],z)
            if w+4>sw or h+4>sh:
                return False
            X,Y=pos[i]
            X,Y=max(0,min(X,sw-w-4)),max(0,min(Y,sh-h-4))
            pos[i]=[X,Y]
            win.geometry(f"{w+4}x{h+4}+{X}+{Y}")
            self.tiles.append((2,2,w,h))
            self.slot_rects.append([X,Y,w+4,h+4])
        return True

    def place(self):
        if canonical_choice(self.layout.get(),("Orizzontale","Verticale","Libere"))=="Libere":
            return self.place_free()
        sw, sh = self.screen.dimensions()
        (ow, oh), self.tiles = tile_layout(self.cfg["sources"], self.zoom.get(), canonical_choice(self.layout.get(),("Orizzontale","Verticale","Libere")),effective_zooms(self.cfg,self.zoom.get()))
        if not ow or not oh or ow > sw or oh > sh:
            return False
        x, y = self.cfg["position"]
        x, y = max(0, min(x, sw-ow)), max(0, min(y, sh-oh))
        self.cfg["position"] = [x, y]
        self.bounds = (ow,oh)
        if self.uses_slot_windows():
            self.slot_rects=[]
            local=[]
            for (tx,ty,tw,th),(win,canvas) in zip(self.tiles,self.free_windows):
                X,Y=x+tx,y+ty
                win.geometry(f"{tw}x{th}+{X}+{Y}")
                self.slot_rects.append([X,Y,tw,th])
                local.append((0,0,tw,th))
            self.tiles=local
        else:
            self.overlay.geometry(f"{ow}x{oh}+{x}+{y}")
        return True

    def show(self):
        if self.selecting or self.visible or self.recording:
            return
        if not self.valid_sources():
            self.status.set(tr("Seleziona prima almeno un'icona valida."))
            return
        self.matcher=[]
        if self.cfg["search"]:
            try:
                self.matcher=self.build_matcher()
            except ValueError:
                self.status.set(tr('Modelli non validi: ripeti la registrazione.'))
                return
        if self.uses_slot_windows():
            self.ensure_free_windows()
        if not self.place():
            self.status.set(tr('Lente troppo grande: riduci lo zoom.'))
            return
        self.visible = True
        self.alert_until={}
        self.last_found=set()
        if self.uses_slot_windows():
            for i in range(len(self.free_windows)):
                if not self.hide_missing(i):
                    self.set_slot_visible(i,True)
        else:
            self.overlay.deiconify()
            self.overlay.lift()
        self.apply_lock()
        self.toggle_button.configure(text=tr('Nascondi lente'))
        self.frame()

    def hide(self):
        self.visible=False
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer=None
        self.overlay.withdraw()
        for win,canvas in self.free_windows:
            win.withdraw()
        self.shown_slots.clear()
        self.toggle_button.configure(text=tr('Mostra lente'))

    def toggle(self):
        if self.visible:
            self.hide()
        else:
            self.show()

    def overlay_bounds(self):
        if self.uses_slot_windows():
            return self.slot_rects
        return [[*self.cfg["position"],*self.bounds]]

    def frame(self):
        self.timer=None
        if not self.visible:
            return
        started=time.perf_counter()
        if not self.valid_sources():
            self.hide()
            self.status.set(tr('Risoluzione cambiata: riseleziona le icone.'))
            return
        bounds=self.overlay_bounds()
        split=self.uses_slot_windows()
        canvases=[c for _,c in self.free_windows] if split else [self.canvas]
        for c in canvases:
            c.delete("all")
        photos=[]
        found=0
        blocked=0
        errors=0
        dynamic=self.cfg["search"]
        crops=[None]*len(self.tiles)
        if dynamic:
            if any(intersects(dynamic,b) for b in bounds):
                blocked=len(crops)
            else:
                try:
                    rgb=read_ppm(self.screen.capture(dynamic))
                    matches=match_icons(rgb,self.matcher)
                    for i,r in enumerate(matches):
                        if r:
                            x,y,w,h=r
                            crops[i]=write_ppm(rgb[y:y+h,x:x+w])
                except (OSError,ValueError):
                    errors=len(crops)
        else:
            for i,src in enumerate(self.cfg["sources"]):
                if any(intersects(src,b) for b in bounds):
                    blocked+=1
                else:
                    try:
                        crops[i]=self.screen.capture(src)
                    except OSError:
                        errors+=1
        now=time.monotonic()
        currently_found={i for i,raw in enumerate(crops) if raw is not None}
        if dynamic and not blocked and not errors:
            for i in currently_found-self.last_found:
                if self.cfg["slot_options"][i]["alert"]:
                    self.alert_until[i]=now+0.9
            self.last_found=currently_found
        zooms=effective_zooms(self.cfg,self.zoom.get())
        for i,(tile,raw) in enumerate(zip(self.tiles,crops)):
            c=canvases[i] if split else canvases[0]
            x,y,w,h=tile
            if raw is not None:
                try:
                    pic=tk.PhotoImage(data=raw,format="PPM")
                    enlarged=zoom_photo(pic,zooms[i])
                    photos.append(enlarged)
                    c.create_image(x,y,image=enlarged,anchor="nw")
                    if self.alert_until.get(i,0)>now:
                        c.create_rectangle(x+1,y+1,x+w-2,y+h-2,outline="#ffdc69",width=3)
                    if split and not self.set_slot_visible(i,True):
                        errors+=1
                    else:
                        found+=1
                    continue
                except tk.TclError:
                    errors+=1
            if split and self.hide_missing(i):
                self.set_slot_visible(i,False)
                continue
            c.create_rectangle(x,y,x+w,y+h,fill="#181b20",outline="#343942")
            c.create_text(x+w//2,y+h//2,text="–",fill="#777")
            if split and not self.set_slot_visible(i,True):
                errors+=1
        self.photos=photos
        if blocked:
            self.status.set(tr('La lente copre la sorgente: spostala.'))
        elif errors:
            self.status.set(tr('Errore di cattura.'))
        else:
            ms=(time.perf_counter()-started)*1000
            self.status.set((tr('Visibili: ') + f'{found}' + '/' + f'{len(crops)}' + ' • ' + f'{ms:.0f}' + tr(' ms per aggiornamento')))
        # No catch-up bursts; 5 FPS default for recognition.
        elapsed=(time.perf_counter()-started)*1000
        self.timer=self.root.after(max(15,round(1000/self.fps.get()-elapsed)),self.frame)

    def apply_lock(self):
        if self.visible:
            windows=[win for i,(win,c) in enumerate(self.free_windows) if i in self.shown_slots] if self.uses_slot_windows() else [self.overlay]
            results=[self.screen.clickthrough(win,self.lock.get()) for win in windows]
            if not all(results):
                self.status.set(tr('Blocco Windows non confermato: prova a nascondere e mostrare la lente.'))
                messagebox.showwarning(tr('Blocco'), tr('Windows non ha confermato il passaggio dei clic. Non posizionare la lente sul personaggio finché il blocco non funziona.'),parent=self.root)

    def drag_start(self,e):
        if not self.lock.get():
            self.drag_origin=(e.x_root,e.y_root,*self.cfg["position"])

    def drag_move(self,e):
        if not self.lock.get() and self.drag_origin:
            a,b,x,y=self.drag_origin
            self.cfg["position"]=[x+e.x_root-a,y+e.y_root-b]
            self.place()

    def free_start(self,e,i):
        if not self.lock.get():
            self.free_drag=(i,e.x_root,e.y_root,*self.cfg["free_positions"][i])

    def free_move(self,e,i):
        if not self.lock.get() and self.free_drag and self.free_drag[0]==i:
            _,a,b,x,y=self.free_drag
            self.cfg["free_positions"][i]=[x+e.x_root-a,y+e.y_root-b]
            self.place_free()

    def drag_end(self,_e):
        self.drag_origin=None
        self.free_drag=None
        self.save()

    def reset_position(self):
        self.cfg["position"]=[32,32]
        self.cfg["free_positions"]=[]
        if self.visible:
            self.place()
        self.save()

    def close(self):
        self.hotkey.stop.set()
        if self.quick_timer is not None:
            self.root.after_cancel(self.quick_timer)
        self.inbox.clear()
        self.root.after_cancel(self.hotkey_timer)
        if self.record_timer is not None:
            self.root.after_cancel(self.record_timer)
        if self.selection_timer is not None:
            self.root.after_cancel(self.selection_timer)
        self.hide()
        self.save()
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    if sys.platform != "win32":
        print(tr('Questa versione è per Windows 10/11.'))
        sys.exit(1)
    App(WindowsScreen()).run()
