

import os, sys, math, random, threading, subprocess, tempfile, re, uuid
from datetime import datetime
from pathlib import Path
from typing import Optional, List


import os, sys
from dotenv import load_dotenv

def load_env():
    base = getattr(sys, "_MEIPASS", os.path.abspath("."))  # ถ้าเป็น .exe จะชี้ไปโฟลเดอร์ชั่วคราว
    env_path = os.path.join(base, ".env")
    load_dotenv(env_path, override=True)

load_env()

# ----- Tkinter -----
from tkinter import (
    Tk, Frame, Label, Text, Entry, Button, Scrollbar, Toplevel, Listbox, SINGLE,
    BOTH, LEFT, RIGHT, Y, X, TOP, BOTTOM, END, DISABLED, NORMAL
)
from tkinter import messagebox
try:
    from tkinter import Canvas
except:
    from tkinter import Canvas

# ----- Imaging / CV -----
try:
    from PIL import Image, ImageTk, ImageDraw
    PIL_OK = True
except Exception:
    PIL_OK = False  # ไม่มี Pillow ก็ยังรันได้ (พื้นหลังจะเป็นสีทึบ)
import cv2
import datetime as dt

# ----- Cloud / .env / LINE / Gemini (optional) -----
from dotenv import load_dotenv
from azure.storage.blob import BlobServiceClient
from azure.core.exceptions import ResourceNotFoundError, ClientAuthenticationError, HttpResponseError
from linebot import LineBotApi
from linebot.models import TextSendMessage

# ====== ENV/CONFIG ======
load_dotenv()
APP_TITLE = "Photharam Beetle — Ultra Console"
ASSETS_DIR = os.path.join(os.path.dirname(__file__), "assets")

def resource_path(rel):
    base = getattr(sys, '_MEIPASS', os.path.abspath("."))
    return os.path.join(base, rel)

def normalize_conn_str(s: str) -> str:
    if not s:
        return s
    s = s.strip().strip('"\'')
    s = s.replace('"', '').replace("'", '')
    s = s.replace(
        'DefaultEndpointsProtocol=DefaultEndpointsProtocol=https',
        'DefaultEndpointsProtocol=https'
    )
    s = re.sub(r'\s+', '', s)
    return s

AZURE_CONNECTION_STRING = normalize_conn_str(os.getenv("AZURE_BLOB_CONNECTION_STRING", ""))
AZURE_CONTAINER = (os.getenv("AZURE_BLOB_CONTAINER", "faces") or "faces").strip().strip('"\'')
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()

# ใช้ชื่อตัวแปร .env แบบนี้ (อย่าใส่ช่องว่างหรือเครื่องหมาย = ในค่า):
# LINE_CHANNEL_ACCESS_TOKEN=xxxxx
# LINE_USER_ID=Uxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
LINE_CHANNEL_ACCESS_TOKEN = os.getenv("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
LINE_USER_ID = os.getenv("LINE_USER_ID", "").strip()

try:
    RECORDING_DURATION = int(os.getenv("RECORDING_DURATION", "5"))
except:
    RECORDING_DURATION = 5

# ---------------------- Gemini Client (optional) ----------------------
class GeminiChatClient:
    def __init__(self):
        if not GEMINI_API_KEY:
            raise RuntimeError("ไม่พบ GEMINI_API_KEY ในไฟล์ .env")
        import google.generativeai as genai
        genai.configure(api_key=GEMINI_API_KEY)

        # พยายามเชื่อมต่อกับรุ่นโมเดลต่าง ๆ ตามลำดับ (fallback หากรุ่นแรกไม่รองรับ)
        preferred_models = [
            "gemini-1.5-flash",
            "gemini-1.5",
            "chat-bison",
        ]
        last_exc = None
        for mdl in preferred_models:
            try:
                self.model = genai.GenerativeModel(mdl)
                self.chat = self.model.start_chat(history=[])
                return
            except Exception as e:
                last_exc = e

        # ถ้าล้มเหลวทั้งหมด ให้แจ้งข้อผิดพลาดชัดเจน
        raise RuntimeError(f"ไม่สามารถเชื่อมต่อกับโมเดล Gemini ได้ (ลองรุ่น: {preferred_models}): {last_exc}")

    def ask(self, text):
        resp = self.chat.send_message(text)
        return (resp.text or "").strip()

# ---------------------- Canvas sugar ----------------------
def _create_round_rectangle(self, x1, y1, x2, y2, radius=25, **kwargs):
    points = [
        x1+radius, y1, x2-radius, y1, x2, y1, x2, y1+radius,
        x2, y2-radius, x2, y2, x2-radius, y2, x1+radius, y2,
        x1, y2, x1, y2-radius, x1, y1+radius, x1, y1
    ]
    return self.create_polygon(points, smooth=True, **kwargs)
Canvas.create_round_rectangle = _create_round_rectangle

# ---------------------- Background (Neon Gradient + Robot) ----------------------
class UltraBackground:
    CSS_STOPS = [
        "#d16ba5", "#c777b9", "#ba83ca", "#aa8fd8", "#9a9ae1", "#8aa7ec",
        "#79b3f4", "#69bff8", "#52cffe", "#41dfff", "#46eefa", "#5ffbf1"
    ]

    def __init__(self, master, width=1280, height=800):
        self.master = master
        self.canvas = Canvas(master, width=width, height=height, highlightthickness=0, bd=0, bg="#0a0f1f")
        self.canvas.pack(fill=BOTH, expand=True)
        self._w, self._h = width, height

        self.c_grid  = "#173052"
        self.c_glow  = "#60a5fa"
        self.c_glow2 = "#a78bfa"
        self.c_eye   = "#7dd3fc"

        self.canvas.bind("<Configure>", self._on_resize)

        self.t = 0.0
        self.blink_timer = 0
        self.blinking = False
        self.arm_phase = 0.0
        self.beam_phase = 0.0
        self._beam_id = None

        self.particles = []
        for _ in range(24):
            self.particles.append({
                "x": random.uniform(0, width),
                "y": random.uniform(0, height),
                "r": random.uniform(2, 6),
                "dx": random.uniform(-0.5, 0.5),
                "dy": random.uniform(-0.25, 0.25),
                "c": random.choice([self.c_glow, self.c_glow2]),
                "id": None
            })

        self._bg_img_tk = None
        self._beam_tk = None
        self.robot = {}

        self._draw_static_bg()
        self._build_robot()
        self._animate()

    @staticmethod
    def _hex_to_rgb(h): 
        h=h.lstrip('#')
        return tuple(int(h[i:i+2],16) for i in (0,2,4))

    @staticmethod
    def _lerp(a,b,t): 
        return tuple(int(a[i]+(b[i]-a[i])*t) for i in range(3))

    def _make_diag_gradient(self, w, h, colors, angle_deg=45):
        # ใช้ได้เฉพาะเมื่อมี Pillow
        base = int(max(w,h)*2.0)
        grad = Image.new("RGB",(base,1))
        px = grad.load()
        rgbs = [self._hex_to_rgb(c) for c in colors]
        n = len(rgbs)
        for x in range(base):
            pos = x/(base-1)
            i = min(int(pos*(n-1)), n-2)
            t = (pos*(n-1))-i
            px[x,0] = self._lerp(rgbs[i], rgbs[i+1], t)
        grad = grad.resize((base, base), Image.LANCZOS)
        grad = grad.rotate(-angle_deg, expand=True, resample=Image.BICUBIC)
        gx,gy = grad.size
        left,top = (gx-w)//2, (gy-h)//2
        grad = grad.crop((left, top, left+w, top+h))
        return grad

    def _make_vignette(self, w, h, strength=0.62):
        img = Image.new("RGBA", (w,h), (0,0,0,0))
        draw = ImageDraw.Draw(img)
        cx, cy = w/2, h/2
        maxr = math.hypot(cx, cy)
        for r in range(int(maxr)):
            a = int(255 * strength * (r/maxr)**1.2)
            color = (10,15,31,a)
            x0, y0 = cx-r, cy-r
            x1, y1 = cx+r, cy+r
            draw.ellipse((x0,y0,x1,y1), outline=color)
        return img

    def _make_beam(self, w, h, phase):
        img = Image.new("RGBA", (w,h), (0,0,0,0))
        draw = ImageDraw.Draw(img)
        width = max(120, int(min(w,h)*0.18))
        offset = int((math.sin(phase)*0.5+0.5)*(w+h))
        for i in range(6):
            alpha = int(80 * (1 - i/6))
            color = (255,255,255, alpha)
            draw.line([(offset-i*10,0), (0,offset-i*10)], fill=color, width=width-i*12)
        return img

    def _compose_background(self, w, h):
        if not PIL_OK:
            return None
        g = self._make_diag_gradient(w, h, self.CSS_STOPS, angle_deg=45).convert("RGBA")
        v = self._make_vignette(w, h, strength=0.62)
        g.alpha_composite(v)
        return g

    def _on_resize(self, e):
        self._w, self._h = e.width, e.height
        self.canvas.delete("all")
        self._draw_static_bg()
        self._build_robot(redraw_only=True)

    def _draw_static_bg(self):
        w,h = self._w, self._h
        base = self._compose_background(w, h) if PIL_OK else None
        self._bg_img_tk = ImageTk.PhotoImage(base) if (PIL_OK and base is not None) else None
        if self._bg_img_tk:
            self.canvas.create_image(0,0, anchor="nw", image=self._bg_img_tk)
        else:
            self.canvas.create_rectangle(0,0,w,h, fill="#0a0f1f", outline="")

        # grid
        horizon = h*0.45
        vanish_x = w/2
        for i in range(13):
            y = h*0.45 + (i**1.25)*12
            self.canvas.create_line(0,y,w,y, fill=self.c_grid)
        for i in range(-14,15):
            x = vanish_x + i*60
            self.canvas.create_line(vanish_x, horizon, x, h, fill=self.c_grid)

        # rings
        for r in (240, 380):
            self.canvas.create_oval(w/2-r, horizon-r, w/2+r, horizon+r, outline=self.c_glow2)

        # particles
        for p in self.particles:
            x,y,rr,c = p["x"],p["y"],p["r"],p["c"]
            p["id"] = self.canvas.create_oval(x-rr,y-rr,x+rr,y+rr, outline=c)

        # beam
        if PIL_OK:
            beam = self._make_beam(w,h, self.beam_phase)
            self._beam_tk = ImageTk.PhotoImage(beam)
            self._beam_id = self.canvas.create_image(0,0, anchor="nw", image=self._beam_tk)
        else:
            self._beam_tk = None
            self._beam_id = None

    def _build_robot(self, redraw_only=False):
        w,h = self._w, self._h
        cx, cy = w*0.82, h*0.53
        scale = max(0.72, min(1.28, w/1280))

        # clear
        for k,i in list(self.robot.items()):
            try: self.canvas.delete(i)
            except: pass
        self.robot.clear()

        body_w, body_h = 210*scale, 240*scale
        bw0, bh0 = cx-body_w/2, cy-body_h/2

        # body
        self.robot["body"] = self.canvas.create_round_rectangle(
            int(bw0), int(bh0), int(bw0+body_w), int(bh0+body_h),
            radius=int(28*scale), fill="#0e1529", outline=self.c_glow, width=2
        )
        # neck
        neck_h = 18*scale
        self.robot["neck"] = self.canvas.create_round_rectangle(
            int(cx-18*scale), int(bh0-neck_h), int(cx+18*scale), int(bh0),
            radius=int(8*scale), fill="#0f172a", outline=self.c_glow2, width=2
        )
        # head
        head_w, head_h = 186*scale, 122*scale
        self.robot["head"] = self.canvas.create_round_rectangle(
            int(cx-head_w/2), int(bh0-neck_h-head_h), int(cx+head_w/2), int(bh0-neck_h),
            radius=int(22*scale), fill="#0b1220", outline=self.c_glow, width=2
        )
        # visor
        visor_h = 42*scale
        self.robot["visor"] = self.canvas.create_round_rectangle(
            int(cx-head_w*0.66), int(bh0-neck_h-head_h*0.55),
            int(cx+head_w*0.66), int(bh0-neck_h-head_h*0.55+visor_h),
            radius=int(16*scale), fill="#071427", outline=self.c_glow2, width=2
        )
        # eyes
        eye_r = 9*scale
        ex1, ex2 = cx-40*scale, cx+40*scale
        ey = bh0-neck_h-head_h*0.55 + visor_h/2
        self.robot["eye1"] = self.canvas.create_oval(int(ex1-eye_r), int(ey-eye_r), int(ex1+eye_r), int(ey+eye_r), fill=self.c_eye, outline="")
        self.robot["eye2"] = self.canvas.create_oval(int(ex2-eye_r), int(ey-eye_r), int(ex2+eye_r), int(ey+eye_r), fill=self.c_eye, outline="")
        # arms
        shoulder_y = bh0 - body_h*0.10
        arm_len = 135*scale
        self.robot["armL"] = self.canvas.create_line(
            int(cx-body_w/2), int(shoulder_y),
            int(cx-body_w/2-arm_len*0.6), int(shoulder_y-arm_len*0.2),
            fill=self.c_glow, width=int(6*scale), capstyle="round"
        )
        self.robot["handL"] = self.canvas.create_oval(
            int(cx-body_w/2-arm_len*0.6-10*scale), int(shoulder_y-arm_len*0.2-10*scale),
            int(cx-body_w/2-arm_len*0.6+10*scale), int(shoulder_y-arm_len*0.2+10*scale),
            outline=self.c_glow2, width=2
        )
        self.robot["armR"] = self.canvas.create_line(
            int(cx+body_w/2), int(shoulder_y),
            int(cx+body_w/2+arm_len*0.5), int(shoulder_y+arm_len*0.05),
            fill=self.c_glow, width=int(6*scale), capstyle="round"
        )
        self.robot["handR"] = self.canvas.create_oval(
            int(cx+body_w/2+arm_len*0.5-10*scale), int(shoulder_y+arm_len*0.05-10*scale),
            int(cx+body_w/2+arm_len*0.5+10*scale), int(shoulder_y+arm_len*0.05+10*scale),
            outline=self.c_glow2, width=2
        )
        # leds
        for i in range(3):
            x0 = bw0 + 24*scale + i*(body_w/3.3)
            y0 = bh0 + body_h*0.20
            self.robot[f"led{i}"] = self.canvas.create_round_rectangle(
                int(x0), int(y0), int(x0+54*scale), int(y0+20*scale),
                radius=int(6*scale), fill="#091225", outline=self.c_glow, width=1
            )
        # base
        base_w = body_w*0.9
        self.robot["base"] = self.canvas.create_oval(
            int(cx-base_w/2), int(bh0+body_h*0.58),
            int(cx+base_w/2), int(bh0+body_h*0.58+22*scale),
            outline=self.c_glow, width=2
        )

    def _animate(self):
        # particles
        for p in self.particles:
            x,y,rr,dx,dy,c,iid = p["x"],p["y"],p["r"],p["dx"],p["dy"],p["c"],p["id"]
            x += dx; y += dy
            if x < -10 or x > self._w+10: dx *= -1
            if y < -10 or y > self._h+10: dy *= -1
            p["x"],p["y"],p["dx"],p["dy"] = x,y,dx,dy
            self.canvas.coords(iid, x-rr,y-rr,x+rr,y+rr)

        # robot micro motion
        self.t += 0.05
        self.arm_phase += 0.12
        head_dx = math.sin(self.t)*2.0
        head_dy = math.cos(self.t*0.7)*1.2
        for k in ("head","visor","eye1","eye2"):
            self.canvas.move(self.robot[k], head_dx, head_dy)

        ax = math.sin(self.arm_phase)*16
        ay = math.cos(self.arm_phase*0.8)*10
        self.canvas.move(self.robot["armL"], ax, ay)
        self.canvas.move(self.robot["handL"], ax, ay)

        # leds pulse
        blink = int((math.sin(self.t*2)+1)*0.5*255)
        for i in range(3):
            color = self._rgba_hex(96,165,250, 0.35 + 0.65*((i*80+blink)%255)/255)
            self.canvas.itemconfig(self.robot[f"led{i}"], fill=color)

        # eyes blink
        self.blink_timer += 1
        if not self.blinking and self.blink_timer > 60*random.uniform(3.0,5.0):
            self.blinking = True; self.blink_timer = 0
        if self.blinking:
            for key in ("eye1","eye2"):
                x0,y0,x1,y1 = self.canvas.coords(self.robot[key])
                cy = (y0+y1)/2
                self.canvas.coords(self.robot[key], x0, cy-1, x1, cy+1)
            if self.blink_timer > 6:
                for key in ("eye1","eye2"):
                    x0,y0,x1,y1 = self.canvas.coords(self.robot[key])
                    cy = (y0+y1)/2
                    self.canvas.coords(self.robot[key], x0, cy-9, x1, cy+9)
                self.blinking = False; self.blink_timer = 0

        # animate beam
        self.beam_phase += 0.04
        if PIL_OK:
            beam = self._make_beam(self._w, self._h, self.beam_phase)
            self._beam_tk = ImageTk.PhotoImage(beam)
            if self._beam_id is None:
                self._beam_id = self.canvas.create_image(0,0, anchor="nw", image=self._beam_tk)
            else:
                self.canvas.itemconfig(self._beam_id, image=self._beam_tk)

        self.canvas.after(33, self._animate)

    @staticmethod
    def _rgba_hex(r,g,b,a=1.0):
        bg=(0x0a,0x0f,0x1f)
        rr=int(r*a + bg[0]*(1-a))
        gg=int(g*a + bg[1]*(1-a))
        bb=int(b*a + bg[2]*(1-a))
        return f"#{rr:02x}{gg:02x}{bb:02x}"

# ---------------------- Azure Video Gallery (Toplevel-friendly) ----------------------
ACCENT = "#00f0ff"
SHADE  = "#0b1020"

def ImageColor_getrgb(hex_color: str):
    hex_color = hex_color.strip().lstrip("#")
    if len(hex_color) == 3:
        hex_color = "".join([c*2 for c in hex_color])
    r = int(hex_color[0:2], 16)
    g = int(hex_color[2:4], 16)
    b = int(hex_color[4:6], 16)
    return (r, g, b)

class AzureVideoGalleryWindow(Toplevel):
    """หน้าต่างแยกสำหรับดูวิดีโอจาก Azure Blob"""
    def __init__(self, master):
        super().__init__(master)
        self.title("CCTP — Azure Video Gallery · Neon 2025")
        self.geometry("1000x640")
        self.configure(bg=SHADE)
        self.minsize(900, 580)

        self.temp_dir = Path(tempfile.gettempdir()) / "cctp_azure_tmp"
        self.temp_dir.mkdir(exist_ok=True)

        self.blob_service: Optional[BlobServiceClient] = None
        self.container_client = None
        self.video_blobs: List[str] = []

        # Header
        header = Frame(self, bg="#0f162e", highlightthickness=0)
        header.pack(side=TOP, fill=X, padx=14, pady=(14, 8))
        Label(header, text="📼  Azure Video Gallery", font=("Segoe UI Semibold", 16),
              fg="white", bg="#0f162e").pack(side=LEFT, padx=(6, 8))
        self.status_label = Label(header, text="Initializing...", font=("Segoe UI", 10),
                                  fg="#a7b5ff", bg="#0f162e")
        self.status_label.pack(side=LEFT, fill=X, expand=True)

        # Body
        body = Frame(self, bg="#0a0f1f"); body.pack(side=TOP, fill=BOTH, expand=True, padx=14, pady=8)

        list_card = Frame(body, bg="#0b1228", highlightbackground=ACCENT, highlightthickness=1)
        list_card.pack(side=LEFT, fill=BOTH, expand=True)
        Label(list_card, text="🎬 Videos", font=("Segoe UI Semibold", 12),
              fg="#e9f2ff", bg="#0b1228", pady=6).pack(side=TOP, fill=X)

        list_wrap = Frame(list_card, bg="#0b1228"); list_wrap.pack(side=TOP, fill=BOTH, expand=True, padx=8, pady=(0, 8))
        self.listbox = Listbox(list_wrap, selectmode=SINGLE, height=18, width=72,
                               bg="#0f1835", fg="#d6e4ff", activestyle="none",
                               highlightthickness=0, bd=0, selectbackground="#1b2b6b",
                               selectforeground="white", font=("Consolas", 11))
        self.listbox.pack(side=LEFT, fill=BOTH, expand=True)
        scrollbar = Scrollbar(list_wrap, command=self.listbox.yview, bg="#0b1228")
        scrollbar.pack(side=RIGHT, fill=Y)
        self.listbox.config(yscrollcommand=scrollbar.set)

        # Control
        control = Frame(body, bg="#0a0f1f"); control.pack(side=RIGHT, fill=Y, padx=(10, 0))
        self._mk_btn(control, "🔄  Refresh", self.refresh_list).pack(pady=(0, 10), fill=X)
        self._mk_btn(control, "▶️  Play Selected", self.play_selected).pack(pady=(0, 10), fill=X)
        self._mk_btn(control, "📂  Temp Folder", self.open_temp_dir).pack(pady=(0, 10), fill=X)
        Label(control, text="Tip: กด ‘Q’ เพื่อปิดหน้าต่างเล่นวิดีโอ",
              fg="#9ad7ff", bg="#0a0f1f", font=("Segoe UI", 9)).pack(pady=(6, 0))

        # Connect in background
        threading.Thread(target=self._connect_and_load, daemon=True).start()

    def _mk_btn(self, parent, text, cmd):
        btn = Button(parent, text=text, command=cmd, fg="#061018", bg=ACCENT,
                     activebackground="#7af6ff", activeforeground="#061018",
                     font=("Segoe UI Semibold", 11), bd=0, relief="flat", cursor="hand2")
        def on_enter(_): btn.config(bg="#7af6ff")
        def on_leave(_): btn.config(bg=ACCENT)
        btn.bind("<Enter>", on_enter); btn.bind("<Leave>", on_leave)
        return btn

    def set_status(self, text: str):
        self.status_label.config(text=text)

    def _connect_and_load(self):
        try:
            if not AZURE_CONNECTION_STRING or "AccountKey=" not in AZURE_CONNECTION_STRING:
                self.set_status("❌ Invalid AZURE_BLOB_CONNECTION_STRING ใน .env")
                return
            if not AZURE_CONTAINER:
                self.set_status("❌ Missing AZURE_BLOB_CONTAINER ใน .env")
                return
            self.set_status("Connecting to Azure…")
            self.blob_service = BlobServiceClient.from_connection_string(AZURE_CONNECTION_STRING)
            self.container_client = self.blob_service.get_container_client(AZURE_CONTAINER)
            self.container_client.get_container_properties()
            self.set_status("✅ Connected. Fetching video list…")
            self._load_videos()
            self.set_status(f"📁 พบ {len(self.video_blobs)} วิดีโอ • เลือกแล้วกด ▶️")
        except ResourceNotFoundError:
            self.set_status(f"❌ Container '{AZURE_CONTAINER}' not found.")
        except ClientAuthenticationError:
            self.set_status("❌ Authentication failed. ตรวจสอบคีย์ใน .env")
        except HttpResponseError as e:
            self.set_status(f"❌ Azure connection failed (HTTP): {getattr(e,'message', e)}")
        except Exception as e:
            self.set_status(f"❌ An error occurred: {e}")

    def _load_videos(self):
        self.video_blobs = []
        self.listbox.delete(0, END)
        try:
            blobs = self.container_client.list_blobs()
            for b in blobs:
                name = (getattr(b, "name", "") or "").strip()
                if name.lower().endswith((".mp4", ".mov", ".mkv", ".avi")):
                    self.video_blobs.append(name)
            self.video_blobs.sort(key=lambda s: s.lower())
            for name in self.video_blobs:
                display_name = name if len(name) <= 100 else f"...{name[-100:]}"
                self.listbox.insert(END, display_name)
            if not self.video_blobs:
                self.set_status("ℹ️ ไม่พบไฟล์วิดีโอในคอนเทนเนอร์นี้")
        except Exception as e:
            self.set_status(f"❌ Failed to load list: {e}")

    def refresh_list(self):
        if not self.container_client:
            self.set_status("⏳ ยังไม่เชื่อมต่อ Azure")
            return
        self.set_status("Refreshing list…")
        threading.Thread(target=self._load_videos, daemon=True).start()

    def play_selected(self):
        if not self.video_blobs:
            self.set_status("ไม่มีวิดีโอให้เล่น")
            return
        sel = self.listbox.curselection()
        if not sel:
            self.set_status("โปรดเลือกวิดีโอจากรายการก่อน")
            return
        blob_name = self.video_blobs[sel[0]]
        threading.Thread(target=self._download_and_play, args=(blob_name,), daemon=True).start()

    def _download_and_play(self, blob_name: str):
        try:
            self.set_status(f"⬇️ กำลังดาวน์โหลด: {blob_name}")
            local_path = self._download_blob_to_temp(blob_name)
            self.set_status(f"✅ ดาวน์โหลดแล้ว: {local_path.name} • Playing… (กด Q เพื่อปิด)")
            self._play_video(local_path)
            self.set_status("พร้อมใช้งาน • เลือกวิดีโออื่นต่อได้เลย")
        except ResourceNotFoundError:
            self.set_status("❌ ไม่พบไฟล์บน Azure แล้ว")
        except ClientAuthenticationError:
            self.set_status("❌ ดาวน์โหลดล้มเหลว: ยืนยันสิทธิ์ไม่ผ่าน")
        except Exception as e:
            self.set_status(f"❌ เล่นวิดีโอล้มเหลว: {e}")

    def _download_blob_to_temp(self, blob_name: str) -> Path:
        blob_client = self.container_client.get_blob_client(blob_name)
        local_path = self.temp_dir / Path(blob_name).name
        with local_path.open("wb") as f:
            data = blob_client.download_blob().readall()
            f.write(data)
        return local_path

    def _play_video(self, local_path: Path):
        cap = cv2.VideoCapture(str(local_path))
        if not cap.isOpened():
            raise RuntimeError("OpenCV failed to open the file.")
        window_name = "Azure CCTV Player"
        cv2.namedWindow(window_name, cv2.WINDOW_NORMAL)
        cv2.resizeWindow(window_name, 960, 540)
        fps = cap.get(cv2.CAP_PROP_FPS)
        delay = int(1000 / fps) if fps and fps > 1 else 25
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            cv2.imshow(window_name, frame)
            key = cv2.waitKey(delay) & 0xFF
            if key == ord("q"):
                break
        cap.release()
        cv2.destroyAllWindows()

    def open_temp_dir(self):
        path = str(self.temp_dir.resolve())
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)
            elif sys.platform == "darwin":
                os.system(f'open "{path}"')
            else:
                os.system(f'xdg-open "{path}"')
        except Exception:
            self.set_status("❌ เปิดโฟลเดอร์ชั่วคราวไม่สำเร็จ")

# ---------------------- CCTV FEED (Face detect + record + Azure + LINE) ----------------------
_cctv_thread = None
_cctv_running = False

def _line_send(message: str):
    """ส่งข้อความไป LINE (ถ้าตั้งค่าไว้)"""
    if not LINE_CHANNEL_ACCESS_TOKEN or not LINE_USER_ID:
        print("[LINE] skipped: no token or user id")
        return
    try:
        api = LineBotApi(LINE_CHANNEL_ACCESS_TOKEN)
        api.push_message(LINE_USER_ID, TextSendMessage(text=message))
        print("[LINE] sent:", message)
    except Exception as e:
        # แสดง error ไว้ใน console เพื่อช่วยดีบัก (เช่น token/user ผิด)
        print("[LINE] error:", e)

def _upload_blob(local_file: str, dest_blob: str):
    """อัปโหลดไฟล์ขึ้น Azure Blob"""
    if not AZURE_CONNECTION_STRING or not AZURE_CONTAINER:
        raise RuntimeError("Azure connection not configured")
    bsc = BlobServiceClient.from_connection_string(AZURE_CONNECTION_STRING)
    bc = bsc.get_blob_client(container=AZURE_CONTAINER, blob=dest_blob)
    with open(local_file, "rb") as f:
        bc.upload_blob(f, overwrite=True)
    print(f"[Azure] uploaded -> {AZURE_CONTAINER}/{dest_blob}")

def _cctv_worker():
    """ทำงานใน thread: เปิดกล้อง, ตรวจจับใบหน้า, บันทึกและอัปโหลดวิดีโอ"""
    global _cctv_running
    _cctv_running = True

    face_cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("[CCTV] Error: cannot open camera")
        _line_send("CCTV Alert: เปิดกล้องไม่สำเร็จ")
        _cctv_running = False
        return

    is_recording = False
    video_writer = None
    video_filename = ""
    start_ts = 0.0
    upload_status = ""

    try:
        while _cctv_running:
            ok, frame = cap.read()
            if not ok:
                break

            frame = cv2.flip(frame, 1)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = face_cascade.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5)

            now_ts = dt.datetime.now().timestamp()

            if len(faces) > 0 and not is_recording:
                is_recording = True
                start_ts = now_ts
                video_filename = f"video_{uuid.uuid4().hex}.mp4"
                h, w = frame.shape[:2]
                fourcc = cv2.VideoWriter_fourcc(*"mp4v")
                video_writer = cv2.VideoWriter(video_filename, fourcc, 20.0, (w, h))
                print("[CCTV] recording ->", video_filename)
                _line_send("CCTV Alert: พบการเคลื่อนไหว/ใบหน้า เริ่มบันทึกวิดีโอ")

            if is_recording and video_writer is not None:
                video_writer.write(frame)
                if (now_ts - start_ts) >= RECORDING_DURATION:
                    is_recording = False
                    video_writer.release()
                    video_writer = None
                    print("[CCTV] stop & upload ->", video_filename)

                    def _do_upload(local=video_filename):
                        try:
                            dest = f"videos/{Path(local).name}"
                            _upload_blob(local, dest)
                            _line_send("ตรวจพบเหตุการณ์และอัปโหลดวิดีโอไปยัง Azure แล้ว")
                        except Exception as e:
                            print("[CCTV] upload error:", e)
                            _line_send(f"CCTV Alert: อัปโหลดล้มเหลว: {e}")
                        finally:
                            try:
                                if os.path.exists(local):
                                    os.remove(local)
                            except:
                                pass

                    threading.Thread(target=_do_upload, daemon=True).start()
                    upload_status = f"Uploading: {video_filename}"

            # overlay
            for (x, y, w, h) in faces:
                cv2.rectangle(frame, (x, y), (x + w, y + h), (0, 0, 255), 2)

            h, w = frame.shape[:2]
            ts = dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            cv2.putText(frame, f"Date: {ts}", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)

            if is_recording:
                cv2.putText(frame, "RECORDING...", (w - 200, 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2, cv2.LINE_AA)

            cv2.putText(frame, "CCTV Feed", (w - 150, 60),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2, cv2.LINE_AA)

            if len(faces) > 0:
                cv2.putText(frame, "ALERT: Face Detected!", (10, h - 60),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2, cv2.LINE_AA)
                if upload_status:
                    cv2.putText(frame, upload_status, (10, h - 30),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 0), 1, cv2.LINE_AA)
            else:
                cv2.putText(frame, "No face detected", (10, h - 30),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 1, cv2.LINE_AA)

            cv2.putText(frame, "Press 'q' to quit.", (10, h - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)

            cv2.imshow("CCTV Feed - Face Detection", frame)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break

    finally:
        try:
            if cap: cap.release()
        except: pass
        try:
            if cv2.getWindowProperty("CCTV Feed - Face Detection", 0) >= 0:
                cv2.destroyAllWindows()
        except:
            try: cv2.destroyAllWindows()
            except: pass
        _cctv_running = False
        print("[CCTV] stopped")

def start_cctv_feed():
    """สตาร์ท thread กล้อง (กันกดซ้ำ)"""
    global _cctv_thread, _cctv_running
    if _cctv_running:
        print("[CCTV] already running")
        return
    _cctv_thread = threading.Thread(target=_cctv_worker, daemon=True)
    _cctv_thread.start()
    print("[CCTV] started")

def stop_cctv_feed():
    """สั่งหยุดกล้อง (จะหยุดเมื่อ loop ใน worker ออก)"""
    global _cctv_running
    _cctv_running = False

# ---------------------- UltraModern App UI ----------------------
class UltraApp:
    def __init__(self, root: Tk):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("1280x800")
        self.root.minsize(1120, 660)
        self.bg = "#0a0f1f"
        self.card = "#0b1220"
        self.ink = "#e5e7eb"
        self.muted = "#9aa5b1"
        self.accent = "#60a5fa"
        self.accent2 = "#a78bfa"
        self.success = "#22c55e"
        self.warn = "#f59e0b"
        self.danger = "#ef4444"
        self.root.configure(bg=self.bg)

        # background layer
        self.bg_layer = UltraBackground(self.root)
        self.root.update_idletasks()

        # layout
        self.sidenav = Frame(self.root, bg=self._glass(0.55), bd=0, highlightthickness=0)
        self.sidenav.place(relx=0.02, rely=0.5, anchor="w", relwidth=0.12, relheight=0.92)

        self.container = Frame(self.root, bg="", highlightthickness=0, bd=0)
        self.container.place(relx=0.56, rely=0.5, anchor="center", relwidth=0.9, relheight=0.92)

        # --- SideNav ---
        Label(self.sidenav, text="🪲", fg=self.ink, bg=self._transparent(),
              font=("Segoe UI", 24, "bold")).pack(side=TOP, pady=(16,12))
        for label, cb in [
            ("🎞️ ", self._open_azure_gallery),
            ("📷", self._start_cctv),
       
        ]:
            self._mk_nav(label, cb).pack(fill=X, padx=12, pady=6)
        Label(self.sidenav, text="v2025", fg=self.muted, bg=self._transparent(),
              font=("Segoe UI", 9)).pack(side=BOTTOM, pady=10)

        # --- AppBar ---
        appbar = Frame(self.container, bg=self._transparent(), highlightthickness=0, bd=0)
        appbar.pack(side=TOP, fill=X, padx=8, pady=(6, 6))

        self.brand = Label(appbar, text="Photharam Beetle — Ultra Console", fg=self.ink,
                           bg=self._transparent(), font=("Segoe UI", 18, "bold"))
        self.brand.pack(side=LEFT, padx=(8,0))

        self.time_lbl = Label(appbar, text=self._now_str(), fg=self.muted, bg=self._glass(0.28),
                              font=("Segoe UI", 10), padx=10, pady=4)
        self.time_lbl.pack(side=RIGHT, padx=6)
        self.status_pill = Label(appbar, text="Connecting Gemini…", fg=self.warn, bg=self._glass(0.30),
                                 font=("Segoe UI", 10, "bold"), padx=10, pady=4)
        self.status_pill.pack(side=RIGHT, padx=6)

        # --- Main body ---
        body = Frame(self.container, bg=self._transparent())
        body.pack(side=TOP, fill=BOTH, expand=True, padx=8, pady=(0,8))

        left = Frame(body, bg=self._glass(0.70), bd=0, highlightthickness=0)
        left.pack(side=LEFT, fill=BOTH, expand=True, padx=(8,6), pady=(8,8))

        lh = Frame(left, bg=self._transparent()); lh.pack(side=TOP, fill=X, padx=16, pady=(14,6))
        Label(lh, text="💬 Chat", fg=self.ink, bg=self._transparent(),
              font=("Segoe UI", 12, "bold")).pack(side=LEFT)
        Label(lh, text="Ctrl + K  •  Command Palette", fg=self.muted, bg=self._transparent(),
              font=("Segoe UI", 9)).pack(side=RIGHT)

        chat_wrap = Frame(left, bg=self._transparent()); chat_wrap.pack(side=TOP, fill=BOTH, expand=True, padx=14, pady=(4,10))
        self.chat = Text(chat_wrap, wrap="word", bg=self._glass(0.62), fg=self.ink,
                         insertbackground=self.ink, relief="flat", height=18, padx=16, pady=14)
        self.chat.pack(side=LEFT, fill=BOTH, expand=True)
        self.chat.config(state=DISABLED)
        scroll = Scrollbar(chat_wrap, command=self.chat.yview); scroll.pack(side=RIGHT, fill=Y)
        self.chat['yscrollcommand'] = scroll.set

        input_row = Frame(left, bg=self._transparent()); input_row.pack(side=BOTTOM, fill=X, padx=16, pady=14)
        self.entry = Entry(input_row, bg=self._glass(0.72), fg=self.ink, insertbackground=self.ink,
                           relief="flat", font=("Segoe UI", 11))
        self.entry.pack(side=LEFT, fill=X, expand=True, ipady=10)
        self.entry.bind("<Return>", lambda e: self.on_send())
        self.send_btn = self._mk_btn(input_row, "ส่งข้อความ ➤", self.on_send); self.send_btn.pack(side=LEFT, padx=(10,0))

        right = Frame(body, bg=self._glass(0.70), bd=0, highlightthickness=0)
        right.pack(side=RIGHT, fill=Y, padx=(6,8), pady=(8,8))

        stats = Frame(right, bg=self._transparent()); stats.pack(side=TOP, fill=X, padx=16, pady=(8,14))
        self._mini_stat(stats, "สถานะระบบ", "Online", self.success).pack(fill=X, pady=6)
        self._mini_stat(stats, "กล้อง", "Ready", self.accent).pack(fill=X, pady=6)
        self._mini_stat(stats, "Storage", "OK", self.accent2).pack(fill=X, pady=6)

        self.status = Label(self.container, text="พร้อมใช้งาน • กำลังเชื่อมต่อ Gemini...",
                            fg=self.muted, bg=self._transparent(), anchor="w", font=("Segoe UI", 10))
        self.status.pack(side=BOTTOM, fill=X, padx=12, pady=(0,6))

        # Init
        self.chat_client = None
        threading.Thread(target=self._init_gemini, daemon=True).start()

        self.root.bind("<Control-k>", self._open_palette)
        self._tick_clock()
        self._append_system("สวัสดีจาก Ultra Console ✨ ลองกด Ctrl+K หรือเปิด 🎥 Azure Gallery / 📡 CCTV ได้เลย!")

    # ---------- UI helpers ----------
    def _glass(self, alpha=0.68):
        bg = (0x0a,0x0f,0x1f)
        fg = (0x0b,0x12,0x20)
        r = int(fg[0]*alpha + bg[0]*(1-alpha))
        g = int(fg[1]*alpha + bg[1]*(1-alpha))
        b = int(fg[2]*alpha + bg[2]*(1-alpha))
        return f"#{r:02x}{g:02x}{b:02x}"

    def _transparent(self): return self.bg
    def _now_str(self): return datetime.now().strftime("%H:%M")

    def _mk_btn(self, parent, text, cmd):
        btn = Button(parent, text=text, command=cmd, bg=self.accent, fg="white",
                     relief="flat", padx=14, pady=10, activebackground="#3b82f6",
                     font=("Segoe UI", 10, "bold"))
        def on_e(e): btn.configure(bg="#4ea4ff")
        def on_l(e): btn.configure(bg=self.accent)
        btn.bind("<Enter>", on_e); btn.bind("<Leave>", on_l)
        return btn

    def _mk_nav(self, text, cb):
        w = Label(self.sidenav, text=text,
                  fg=self.ink, bg=self._glass(0.50), padx=12, pady=10,
                  font=("Segoe UI", 12))
        def on_e(e): w.configure(bg=self._glass(0.65))
        def on_l(e): w.configure(bg=self._glass(0.50))
        def on_c(e): cb()
        w.bind("<Enter>", on_e); w.bind("<Leave>", on_l); w.bind("<Button-1>", on_c)
        return w

    def _mini_stat(self, parent, title, value, color):
        card = Frame(parent, bg=self._glass(0.55))
        Label(card, text=title, fg=self.muted, bg=self._transparent(), font=("Segoe UI", 9)).pack(anchor="w", padx=10, pady=(8,0))
        v = Label(card, text=value, fg=color, bg=self._transparent(), font=("Segoe UI", 14, "bold"))
        v.pack(anchor="w", padx=10, pady=(0,8))
        return card

    def _tick_clock(self):
        self.time_lbl.config(text=self._now_str())
        self.root.after(1000, self._tick_clock)

    # ---------- Chat ----------
    def _append(self, who, text, role="user"):
        self.chat.config(state=NORMAL)
        ts = datetime.now().strftime("%H:%M")
        prefix = {"user": "คุณ", "bot": "Gemini", "sys": "ระบบ"}[role]
        bubble = f"{prefix} [{ts}]\n{text}\n\n"
        self.chat.insert(END, bubble)
        self.chat.see(END)
        self.chat.config(state=DISABLED)

    def _append_user(self, text): self._append("คุณ", text, "user")
    def _append_bot(self, text): self._append("Gemini", text, "bot")
    def _append_system(self, text): self._append("ระบบ", text, "sys")
    def _set_status(self, text): self.status.config(text=text)

    # ---------- Gemini ----------
    def _init_gemini(self):
        if not GEMINI_API_KEY:
            self._set_status("ไม่ตั้งค่า GEMINI_API_KEY ก็ใช้งานโหมดไม่มีแชทได้ ✅")
            self.status_pill.config(text="Chat disabled", fg=self.warn)
            return
        try:
            self.chat_client = GeminiChatClient()
            self._set_status("")
            self.status_pill.config(text="Connected • Gemini", fg=self.success)
        except Exception as e:
            self._set_status("เชื่อมต่อ Gemini ไม่สำเร็จ ❌")
            self.status_pill.config(text="Gemini Error", fg=self.danger)
            messagebox.showerror("Gemini Error", str(e))

    def on_send(self):
        text = self.entry.get().strip()
        if not text: return
        self.entry.delete(0, END)
        self._append_user(text)
        if not self.chat_client:
            self._append_system("ยังไม่พร้อมเชื่อมต่อ Gemini หรือปิดการใช้งานอยู่.")
            return
        self._set_status("กำลังส่งคำถามไปยัง Gemini…")
        threading.Thread(target=self._ask_gemini, args=(text,), daemon=True).start()

    def _ask_gemini(self, text):
        try:
            ans = self.chat_client.ask(text)
            self._append_bot(ans if ans else "(ไม่มีข้อความตอบกลับ)")
            self._set_status("พร้อมใช้งาน")
        except Exception as e:
            self._append_system(f"เกิดข้อผิดพลาด: {e}")
            self._set_status("ผิดพลาดขณะถาม Gemini")

    # ---------- External scripts ----------
    def _run_script(self, script_name):
        p = os.path.join(os.path.dirname(__file__), script_name)
        if not os.path.exists(p):
            messagebox.showerror("ไม่พบไฟล์", f"หาไฟล์ {script_name} ไม่เจอ")
            return
        try:
            flags = 0
            if os.name == "nt":
                flags = subprocess.CREATE_NO_WINDOW
            subprocess.Popen([sys.executable, p], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=flags)
            self._toast(f"รัน {script_name} แล้ว")
        except Exception as e:
            messagebox.showerror("รันไม่สำเร็จ", str(e))

    # ---------- Azure Gallery opener ----------
    def _open_azure_gallery(self):
        if not AZURE_CONNECTION_STRING or "AccountKey=" not in AZURE_CONNECTION_STRING:
            messagebox.showerror("Azure", "โปรดตั้งค่า AZURE_BLOB_CONNECTION_STRING ใน .env ให้ถูกต้อง")
            return
        AzureVideoGalleryWindow(self.root)

    # ---------- CCTV starter ----------
    def _start_cctv(self):
        if not AZURE_CONNECTION_STRING or not AZURE_CONTAINER:
            messagebox.showerror("CCTV", "กรุณาตั้งค่า AZURE_BLOB_CONNECTION_STRING/CONTAINER ใน .env ให้ครบ")
            return
        if not cv2:
            messagebox.showerror("CCTV", "ไม่พบ OpenCV")
            return
        self._append_system("เริ่มต้นกล้อง CCTV (กด 'q' ในหน้าต่างกล้องเพื่อออก)")
        start_cctv_feed()

    # ---------- Toast ----------
    def _toast(self, msg):
        t = Toplevel(self.root)
        t.overrideredirect(True)
        t.configure(bg=self._glass(0.75))
        Label(t, text=msg, fg=self.ink, bg=self._transparent(), font=("Segoe UI", 10, "bold"),
              padx=16, pady=10).pack()
        self.root.update_idletasks()
        x = self.root.winfo_x() + self.root.winfo_width()//2 - 120
        y = self.root.winfo_y() + self.root.winfo_height() - 80
        t.geometry(f"240x48+{x}+{y}")
        t.after(1600, t.destroy)

    # ---------- Command Palette ----------
    def _open_palette(self, event=None):
        pal = Toplevel(self.root)
        pal.title("Command Palette")
        pal.geometry("540x400+120+120")
        pal.configure(bg=self.bg)
        pal.transient(self.root); pal.grab_set()

        Label(pal, text="ค้นหาคำสั่งอย่างรวดเร็ว", fg=self.ink, bg=self.bg,
              font=("Segoe UI", 12, "bold")).pack(side=TOP, anchor="w", padx=14, pady=(12,6))
        q = Entry(pal, bg=self._glass(0.72), fg=self.ink, insertbackground=self.ink,
                  relief="flat", font=("Segoe UI", 11))
        q.pack(side=TOP, fill=X, padx=14, pady=(0,10), ipady=8)

        cmds = [
            ("ส่งข้อความ 'สถานะระบบ'", lambda: self._append_system("ระบบทำงานปกติ ✅")),
            ("เปิด 🎥 Azure Gallery", self._open_azure_gallery),
           
        ]
        list_frame = Frame(pal, bg=self._transparent()); list_frame.pack(fill=BOTH, expand=True, padx=14, pady=(0,14))
        rows = []
        for label, cb in cmds:
            r = Label(list_frame, text=label, fg=self.ink, bg=self._glass(0.60),
                      padx=12, pady=10, anchor="w", font=("Segoe UI", 10))
            def mk(cb=cb, pal=pal):
                def _do(e=None):
                    try: cb()
                    finally: pal.destroy()
                return _do
            r.bind("<Button-1>", mk()); r.pack(fill=X, pady=4)
            def on_e(e, w=r): w.configure(bg=self._glass(0.72))
            def on_l(e, w=r): w.configure(bg=self._glass(0.60))
            r.bind("<Enter>", on_e); r.bind("<Leave>", on_l)
            rows.append((label, r, cb))

        def filter_list(*_):
            text = q.get().lower().strip()
            for _, w, _ in rows: w.pack_forget()
            for label, w, _ in rows:
                if text in label.lower(): w.pack(fill=X, pady=4)
        q.bind("<KeyRelease>", filter_list)
        q.focus_set()

# ---------------------- main ----------------------
def main():
    root = Tk()
    app = UltraApp(root)
    root.mainloop()

if __name__ == "__main__":
    main()
