"""
Painel do icone da bandeja (substitui o menu cinza padrao do Windows).

Janela sem borda nas cores de cada bot (tema), com o logo,
o status do bot e os atalhos. Roda numa thread propria do Tkinter; as outras
threads so pedem para mostrar o painel pela fila.
"""
import ctypes
import queue
import threading
from ctypes import wintypes
from pathlib import Path

# cores de cada bot (fundo, destaque, texto...). Premier League IOS: azul-marinho + dourado.
TEMA_LIGA = {"fundo": "#0b2236", "hover": "#163a58", "destaque": "#e2b83e", "texto": "#eee6d2",
             "apagado": "#8fa3b5", "linha": "#23435f", "perigo": "#e05a4f", "aviso": "#f0b429",
             "fonte_titulo": ("Georgia", 11, "bold")}

ICONE_FONTE = "Segoe Fluent Icons"
GLIFOS = {"logs": "", "erros": "", "pasta": "",
          "reiniciar": "", "desligar": ""}

user32 = ctypes.windll.user32


def _dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:  # noqa: BLE001
        try:
            user32.SetProcessDPIAware()
        except Exception:  # noqa: BLE001
            pass


def _area_util():
    r = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(r), 0)   # SPI_GETWORKAREA
    return r.left, r.top, r.right, r.bottom


def _botao_apertado():
    return bool(user32.GetAsyncKeyState(0x01) & 0x8000 or user32.GetAsyncKeyState(0x02) & 0x8000)


def _cursor():
    p = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def _logo_recortado(arq: Path, lado: int):
    """Logo sem o fundo preto (flood fill a partir dos cantos)."""
    from PIL import Image, ImageDraw
    img = Image.open(arq).convert("RGBA")
    w, h = img.size
    cantos = ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))
    for canto in cantos:
        if img.getpixel(canto) == (0, 0, 0, 255):
            ImageDraw.floodfill(img, canto, (0, 0, 0, 0), thresh=40)
    if all(img.getpixel(c)[3] == 255 for c in cantos):          # fundo colorido: cantos arredondados
        mascara = Image.new("L", img.size, 0)
        ImageDraw.Draw(mascara).rounded_rectangle((0, 0, w - 1, h - 1), radius=w // 5, fill=255)
        img.putalpha(mascara)
    bbox = img.getbbox()
    if bbox:
        img = img.crop(bbox)
    img.thumbnail((lado, lado), Image.Resampling.LANCZOS)
    return img


class Painel:
    def __init__(self, titulo, arq_logo, status, acoes, tema=None):
        """
        status(): -> (cor, texto) chamado toda vez que o painel abre.
        acoes: lista de (chave_glifo, texto, funcao, perigo) ou None para divisoria.
        """
        self.titulo = titulo
        self.t = {**TEMA_LIGA, **(tema or {})}
        self.arq_logo = Path(arq_logo)
        self.status = status
        self.acoes = acoes
        self.fila = queue.Queue()
        self.pronto = threading.Event()
        self.ok = False
        threading.Thread(target=self._thread, daemon=True, name="painel-tray").start()
        self.pronto.wait(10)

    # ---- chamado de qualquer thread --------------------------------------
    def mostrar(self):
        x, y = _cursor()
        self.fila.put(("mostrar", x, y))

    # ---- thread do Tk ----------------------------------------------------
    def _thread(self):
        try:
            _dpi_aware()
            import tkinter as tk
            from PIL import ImageTk
            self.tk = tk
            self.root = tk.Tk()
            self.root.withdraw()
            self.esc = self.root.winfo_fpixels("1i") / 96.0
            self._montar(ImageTk)
            self.ok = True
        except Exception:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            self.pronto.set()
            return
        self.pronto.set()
        self.root.after(40, self._ler_fila)
        self.root.mainloop()

    def px(self, v):
        return int(round(v * self.esc))

    def _montar(self, ImageTk):
        tk = self.tk
        win = tk.Toplevel(self.root)
        win.withdraw()
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        win.configure(bg=self.t["fundo"])
        self.win = win

        caixa = tk.Frame(win, bg=self.t["fundo"], padx=self.px(6), pady=self.px(6))
        caixa.pack(fill="both", expand=True)

        # cabecalho: logo + nome + status
        topo = tk.Frame(caixa, bg=self.t["fundo"], padx=self.px(8), pady=self.px(6))
        topo.pack(fill="x")
        self._logo = None
        if self.arq_logo.is_file():
            try:
                self._logo = ImageTk.PhotoImage(_logo_recortado(self.arq_logo, self.px(40)))
                tk.Label(topo, image=self._logo, bg=self.t["fundo"]).pack(side="left", padx=(0, self.px(10)))
            except Exception:  # noqa: BLE001
                self._logo = None
        textos = tk.Frame(topo, bg=self.t["fundo"])
        textos.pack(side="left", fill="x")
        tk.Label(textos, text=self.titulo, bg=self.t["fundo"], fg=self.t["destaque"],
                 font=self.t["fonte_titulo"], anchor="w").pack(fill="x")
        linha_st = tk.Frame(textos, bg=self.t["fundo"])
        linha_st.pack(fill="x", pady=(self.px(2), 0))
        self.ponto = tk.Label(linha_st, text="●", bg=self.t["fundo"], fg=self.t["aviso"], font=("Segoe UI", 8))
        self.ponto.pack(side="left")
        self.txt_status = tk.Label(linha_st, text="", bg=self.t["fundo"], fg=self.t["apagado"],
                                   font=("Segoe UI", 9), anchor="w")
        self.txt_status.pack(side="left", padx=(self.px(4), 0))

        self._divisoria(caixa, forte=True)
        for acao in self.acoes:
            if acao is None:
                self._divisoria(caixa)
            else:
                self._item(caixa, *acao)

        win.bind("<Escape>", lambda e: self._esconder())
        win.update_idletasks()
        self._sem_barra_de_tarefas()

    def _divisoria(self, pai, forte=False):
        self.tk.Frame(pai, bg=self.t["destaque"] if forte else self.t["linha"], height=1).pack(
            fill="x", padx=self.px(8), pady=self.px(5))

    def _item(self, pai, chave, texto, funcao, perigo=False):
        tk = self.tk
        linha = tk.Frame(pai, bg=self.t["fundo"], cursor="hand2")
        linha.pack(fill="x")
        barra = tk.Frame(linha, bg=self.t["fundo"], width=self.px(3))
        barra.pack(side="left", fill="y")
        ic = tk.Label(linha, text=GLIFOS.get(chave, ""), bg=self.t["fundo"], fg=self.t["apagado"],
                      font=(ICONE_FONTE, 11), width=2)
        ic.pack(side="left", padx=(self.px(8), self.px(6)), pady=self.px(7))
        lb = tk.Label(linha, text=texto, bg=self.t["fundo"], fg=self.t["texto"], font=("Segoe UI", 10), anchor="w")
        lb.pack(side="left", fill="x", expand=True, padx=(0, self.px(28)))
        partes = (linha, ic, lb)
        cor_destaque = self.t["perigo"] if perigo else self.t["destaque"]

        def entrar(_e):
            for w in partes:
                w.configure(bg=self.t["hover"])
            barra.configure(bg=cor_destaque)
            ic.configure(fg=cor_destaque)

        def sair(_e):
            for w in partes:
                w.configure(bg=self.t["fundo"])
            barra.configure(bg=self.t["fundo"])
            ic.configure(fg=self.t["apagado"])

        def clicar(_e):
            sair(None)
            self._esconder()
            threading.Thread(target=funcao, daemon=False).start()

        for w in (linha, barra, ic, lb):
            w.bind("<Enter>", entrar)
            w.bind("<Leave>", sair)
            w.bind("<ButtonRelease-1>", clicar)

    def _ler_fila(self):
        try:
            while True:
                cmd = self.fila.get_nowait()
                if cmd[0] == "mostrar":
                    self._mostrar(cmd[1], cmd[2])
        except queue.Empty:
            pass
        self.root.after(40, self._ler_fila)

    def _hwnd(self):
        return user32.GetAncestor(self.win.winfo_id(), 2) or self.win.winfo_id()

    def _sem_barra_de_tarefas(self):
        """WS_EX_TOOLWINDOW: o painel nao ganha botao "python" na barra de tarefas."""
        try:
            hwnd = self._hwnd()
            ex = user32.GetWindowLongW(hwnd, -20)                      # GWL_EXSTYLE
            novo = (ex | 0x00000080) & ~0x00040000                     # +TOOLWINDOW -APPWINDOW
            if novo != ex:
                user32.SetWindowLongW(hwnd, -20, novo)
        except Exception:  # noqa: BLE001
            pass

    def _estilo_win11(self):
        """Cantos arredondados e borda na cor de destaque pelo DWM (Windows 11). Falha em silencio."""
        try:
            dwm = ctypes.windll.dwmapi
            hwnd = self._hwnd()
            canto = ctypes.c_int(2)                                    # DWMWCP_ROUND
            dwm.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(canto), 4)
            r, g, b = (int(self.t["destaque"][i:i + 2], 16) for i in (1, 3, 5))
            borda = ctypes.c_uint(r | (g << 8) | (b << 16))           # COLORREF (BGR)
            if dwm.DwmSetWindowAttribute(hwnd, 34, ctypes.byref(borda), 4) != 0:
                raise OSError
        except Exception:  # noqa: BLE001
            self.win.configure(highlightthickness=1, highlightbackground=self.t["destaque"])

    def _mostrar(self, cx, cy):
        try:
            cor, texto = self.status()
        except Exception:  # noqa: BLE001
            cor, texto = self.t["aviso"], ""
        self.ponto.configure(fg=cor)
        self.txt_status.configure(text=texto)

        win = self.win
        win.attributes("-alpha", 0.0)
        self._sem_barra_de_tarefas()
        win.deiconify()
        win.update_idletasks()
        w, h = win.winfo_reqwidth(), win.winfo_reqheight()
        esq, topo, dir_, baixo = _area_util()
        x = min(max(cx - w + self.px(12), esq + self.px(8)), dir_ - w - self.px(8))
        y = cy - h - self.px(12)
        if y < topo + self.px(8):
            y = min(cy + self.px(12), baixo - h - self.px(8))
        win.geometry(f"{w}x{h}+{x}+{y}")
        if not getattr(self, "_estilizado", False):
            self._estilo_win11()
            self._estilizado = True
        win.lift()
        try:
            user32.SetForegroundWindow(self._hwnd())
        except Exception:  # noqa: BLE001
            pass
        win.focus_force()
        self._aberto = True
        self._fade(0.0)
        self.root.after(250, self._vigiar_clique_fora)

    def _fade(self, a):
        a = min(1.0, a + 0.25)
        self.win.attributes("-alpha", a)
        if a < 1.0:
            self.root.after(15, self._fade, a)

    def _vigiar_clique_fora(self):
        if not getattr(self, "_aberto", False):
            return
        if _botao_apertado():
            x, y = _cursor()
            wx, wy = self.win.winfo_rootx(), self.win.winfo_rooty()
            if not (wx <= x < wx + self.win.winfo_width() and wy <= y < wy + self.win.winfo_height()):
                self._esconder()
                return
        self.root.after(60, self._vigiar_clique_fora)

    def _esconder(self):
        self._aberto = False
        self.win.withdraw()


def status_do_bot(pegar_bot):
    """Status pronto para o painel: vigia o bot do discord.py e lembra desde quando esta online."""
    import time
    info = {"desde": None, "online": False}

    def vigiar():
        while True:
            try:
                b = pegar_bot()
                ok = bool(b is not None and b.is_ready() and not b.is_closed())
            except Exception:  # noqa: BLE001
                ok = False
            if ok and not info["online"]:
                info["desde"] = time.strftime("%d/%m %H:%M")
            info["online"] = ok
            time.sleep(2)

    threading.Thread(target=vigiar, daemon=True, name="painel-status").start()

    def status():
        if info["online"]:
            return "#3ecf75", f"Online desde {info['desde']}"
        return "#f0b429", "Conectando ao Discord..."
    return status


def usar_no_icone(icone, painel):
    """Clique (esquerdo ou direito) no icone do pystray abre o painel no lugar do menu cinza."""
    from pystray._util import win32 as w32
    if not painel.ok:
        return False
    original = icone._message_handlers[w32.WM_NOTIFY]

    def ao_clicar(wparam, lparam):
        if lparam in (w32.WM_LBUTTONUP, w32.WM_RBUTTONUP):
            painel.mostrar()
        else:
            original(wparam, lparam)

    icone._message_handlers[w32.WM_NOTIFY] = ao_clicar
    return True
