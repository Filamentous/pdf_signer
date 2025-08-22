"""
Signature to PDF Placer (Tkinter + PyMuPDF)
------------------------------------------
- Draw or load a signature (transparent PNG).
- Open a PDF, visually pick a location by clicking on a page preview.
- Adjust scale and export a new signed PDF.

Dependencies: pip install pymupdf pillow

Author: Hunter Tourond
"""
import io
import fitz  # PyMuPDF
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from PIL import Image, ImageTk, ImageDraw

APP_TITLE = "Signature → PDF (Tkinter)"
DEFAULT_CANVAS_W = 700
DEFAULT_CANVAS_H = 250
STROKE_WIDTH_DEFAULT = 3

class SignatureModel:
    def __init__(self, width=DEFAULT_CANVAS_W, height=DEFAULT_CANVAS_H):
        self.width = width
        self.height = height
        self.clear()

    def clear(self):
        self.image = Image.new("RGBA", (self.width, self.height), (0, 0, 0, 0))
        self.draw = ImageDraw.Draw(self.image)

    def draw_line(self, x1, y1, x2, y2, width=STROKE_WIDTH_DEFAULT, color=(0,0,0,255)):
        self.draw.line((x1, y1, x2, y2), fill=color, width=width, joint="curve")

    def export_png_bytes(self):
        if self.image.getbbox() is None:
            empty = Image.new("RGBA", (2,2), (0,0,0,0))
            buf = io.BytesIO()
            empty.save(buf, format="PNG")
            return buf.getvalue(), (2,2)
        bbox = self.image.getbbox()
        cropped = self.image.crop(bbox)
        buf = io.BytesIO()
        cropped.save(buf, format="PNG")
        return buf.getvalue(), cropped.size

    def load_from_file(self, path):
        img = Image.open(path).convert("RGBA")
        self.image = img
        self.width, self.height = img.size
        self.draw = ImageDraw.Draw(self.image)

class PDFPreview(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.doc = None
        self.page_index = 0
        self.page_image = None
        self.photo = None
        self.render_zoom = 1.5
        self.disp_scale = 1.0
        self.place_point = None
        self.sig_preview_imgtk = None
        self.sig_scale = 1.0
        self.signature_png = None
        self.signature_px_size = (0,0)
        self.topbar = ttk.Frame(self)
        self.topbar.pack(fill="x", pady=(0,4))
        self.btn_open = ttk.Button(self.topbar, text="Open PDF…", command=self.open_pdf)
        self.btn_open.pack(side="left")
        self.page_var = tk.IntVar(value=1)
        self.page_spin = ttk.Spinbox(self.topbar, from_=1, to=1, width=5, textvariable=self.page_var, command=self.on_page_spin)
        self.page_spin.pack(side="left", padx=(8,4))
        self.lbl_pages = ttk.Label(self.topbar, text="/ 0")
        self.lbl_pages.pack(side="left")
        ttk.Label(self.topbar, text="Signature scale:").pack(side="left", padx=(12,4))
        self.scale_var = tk.DoubleVar(value=1.0)
        self.scale_widget = ttk.Scale(self.topbar, from_=0.2, to=3.0, orient="horizontal", variable=self.scale_var, command=self.on_scale_change)
        self.scale_widget.pack(side="left", fill="x", expand=True, padx=(0,8))
        self.btn_clear_place = ttk.Button(self.topbar, text="Clear placement", command=self.clear_placement, state="disabled")
        self.btn_clear_place.pack(side="right")
        self.canvas = tk.Canvas(self, bg="#f5f5f5", highlightthickness=1, highlightbackground="#ccc", cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.canvas.bind("<Button-1>", self.on_click)

    def open_pdf(self):
        path = filedialog.askopenfilename(title="Open PDF", filetypes=[("PDF files", "*.pdf")])
        if not path:
            return
        try:
            self.doc = fitz.open(path)
        except Exception as e:
            messagebox.showerror("Open PDF failed", f"{e}")
            return
        self.page_index = 0
        self.page_spin.config(to=self.doc.page_count, state="normal")
        self.page_var.set(1)
        self.lbl_pages.config(text=f"/ {self.doc.page_count}")
        self.place_point = None
        self.btn_clear_place.config(state="disabled")
        self.render_current_page()
        self.redraw()

    def on_page_spin(self):
        if not self.doc:
            return
        idx = int(self.page_var.get()) - 1
        idx = max(0, min(idx, self.doc.page_count-1))
        self.page_index = idx
        self.place_point = None
        self.btn_clear_place.config(state="disabled")
        self.render_current_page()
        self.redraw()

    def render_current_page(self):
        if not self.doc:
            return
        page = self.doc.load_page(self.page_index)
        mat = fitz.Matrix(self.render_zoom, self.render_zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        self.page_image = img

    def clear_placement(self):
        self.place_point = None
        self.btn_clear_place.config(state="disabled")
        self.redraw()

    def on_scale_change(self, _evt=None):
        self.sig_scale = max(0.2, min(3.0, float(self.scale_var.get())))
        self.redraw()

    def on_click(self, event):
        if not self.page_image or not self.signature_png:
            return
        self.place_point = (event.x, event.y)
        self.btn_clear_place.config(state="normal")
        self.redraw()

    def set_signature(self, signature_png_bytes, signature_px_size):
        self.signature_png = signature_png_bytes
        self.signature_px_size = signature_px_size
        self.redraw()

    def compute_disp_scale(self):
        if not self.page_image:
            return 1.0
        cw = max(1, self.canvas.winfo_width() - 16)
        ch = max(1, self.canvas.winfo_height() - 16)
        iw, ih = self.page_image.size
        scale_w = cw / iw
        scale_h = ch / ih
        return min(scale_w, scale_h, 1.0)

    def redraw(self):
        self.canvas.delete("all")
        if not self.page_image:
            self.canvas.create_text(
                self.canvas.winfo_width()//2,
                self.canvas.winfo_height()//2,
                text="Open a PDF to begin…",
                fill="#666"
            )
            return
        self.disp_scale = self.compute_disp_scale()
        iw, ih = self.page_image.size
        disp_w = int(iw * self.disp_scale)
        disp_h = int(ih * self.disp_scale)
        img_disp = self.page_image.resize((disp_w, disp_h), Image.BILINEAR)
        self.photo = ImageTk.PhotoImage(img_disp)
        x0 = (self.canvas.winfo_width() - disp_w)//2
        y0 = (self.canvas.winfo_height() - disp_h)//2
        self.canvas.create_image(x0, y0, image=self.photo, anchor="nw")
        self.canvas.create_rectangle(x0, y0, x0+disp_w, y0+disp_h, outline="#aaa")
        if self.signature_png and self.signature_px_size and self.place_point:
            sig_w_px, sig_h_px = self.signature_px_size
            prev_w = int(sig_w_px * self.sig_scale * self.disp_scale)
            prev_h = int(sig_h_px * self.sig_scale * self.disp_scale)
            if prev_w < 1 or prev_h < 1:
                return
            try:
                sig_img = Image.open(io.BytesIO(self.signature_png)).convert("RGBA")
                sig_preview = sig_img.resize((prev_w, prev_h), Image.LANCZOS)
                self.sig_preview_imgtk = ImageTk.PhotoImage(sig_preview)
            except Exception:
                self.sig_preview_imgtk = None
            px, py = self.place_point
            top_left = (px, py)
            top_left = (
                max(x0, min(top_left[0], x0 + disp_w - prev_w)),
                max(y0, min(top_left[1], y0 + disp_h - prev_h))
            )
            if self.sig_preview_imgtk:
                self.canvas.create_image(top_left[0], top_left[1], image=self.sig_preview_imgtk, anchor="nw")
            self.canvas.create_rectangle(top_left[0], top_left[1], top_left[0]+prev_w, top_left[1]+prev_h, outline="#0a84ff")
            self.place_point = top_left

    def export_signed_pdf(self, out_path):
        if not (self.doc and self.signature_png and self.signature_px_size and self.place_point):
            raise RuntimeError("Missing PDF, signature, or placement.")
        page = self.doc.load_page(self.page_index)
        iw, ih = self.page_image.size
        disp_w = int(iw * self.disp_scale)
        disp_h = int(ih * self.disp_scale)
        x0 = (self.canvas.winfo_width() - disp_w)//2
        y0 = (self.canvas.winfo_height() - disp_h)//2
        sx, sy = self.place_point
        sig_w_px, sig_h_px = self.signature_px_size
        prev_w = int(sig_w_px * self.sig_scale * self.disp_scale)
        prev_h = int(sig_h_px * self.sig_scale * self.disp_scale)
        page_x = (sx - x0) / (self.render_zoom * self.disp_scale)
        page_y = (sy - y0) / (self.render_zoom * self.disp_scale)
        sig_w_pts = prev_w / (self.render_zoom * self.disp_scale)
        sig_h_pts = prev_h / (self.render_zoom * self.disp_scale)
        rect = fitz.Rect(page_x, page_y, page_x + sig_w_pts, page_y + sig_h_pts)
        page.insert_image(rect, stream=self.signature_png, keep_proportion=False, overlay=True)
        self.doc.save(out_path)
        return out_path

class SignatureDrawer(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.model = SignatureModel()
        self.prev = None
        self.stroke_var = tk.IntVar(value=STROKE_WIDTH_DEFAULT)
        self.ink_color = (0,0,0,255)
        top = ttk.Frame(self)
        top.pack(fill="x", pady=(0,4))
        self.btn_clear = ttk.Button(top, text="Clear", command=self.clear)
        self.btn_clear.pack(side="left")
        ttk.Label(top, text="Stroke:").pack(side="left", padx=(8,4))
        self.stroke_spin = ttk.Spinbox(top, from_=1, to=12, width=4, textvariable=self.stroke_var)
        self.stroke_spin.pack(side="left")
        self.btn_load = ttk.Button(top, text="Load PNG…", command=self.load_png)
        self.btn_load.pack(side="left", padx=(8,0))
        self.btn_save = ttk.Button(top, text="Save PNG…", command=self.save_png)
        self.btn_save.pack(side="left", padx=(8,0))
        self.canvas = tk.Canvas(self, bg="#ffffff", width=self.model.width, height=self.model.height, cursor="pencil", highlightthickness=1, highlightbackground="#ccc")
        self.canvas.pack()
        self.canvas.bind("<ButtonPress-1>", self.on_down)
        self.canvas.bind("<B1-Motion>", self.on_move)
        self.canvas.bind("<ButtonRelease-1>", self.on_up)
        self._draw_checkerboard()

    def _draw_checkerboard(self):
        size = 12
        w = self.model.width
        h = self.model.height
        for y in range(0, h, size):
            for x in range(0, w, size):
                if (x//size + y//size) % 2 == 0:
                    self.canvas.create_rectangle(x, y, x+size, y+size, fill="#f0f0f0", outline="")
                else:
                    self.canvas.create_rectangle(x, y, x+size, y+size, fill="#ffffff", outline="")

    def redraw_from_model(self):
        self.canvas.delete("stroke")

    def clear(self):
        self.model.clear()
        self.canvas.delete("all")
        self._draw_checkerboard()

    def on_down(self, event):
        self.prev = (event.x, event.y)

    def on_move(self, event):
        if self.prev is None:
            return
        x1,y1 = self.prev
        x2,y2 = event.x, event.y
        w = int(self.stroke_var.get())
        self.canvas.create_line(x1, y1, x2, y2, fill="#000000", width=w, capstyle="round", smooth=True, tags="stroke")
        self.model.draw_line(x1, y1, x2, y2, width=w, color=self.ink_color)
        self.prev = (x2,y2)

    def on_up(self, event):
        self.prev = None

    def get_signature_bytes_and_size(self):
        return self.model.export_png_bytes()

    def load_png(self):
        path = filedialog.askopenfilename(title="Load signature PNG", filetypes=[("PNG images", "*.png")])
        if not path:
            return
        try:
            self.model.load_from_file(path)
        except Exception as e:
            messagebox.showerror("Load failed", f"{e}")
            return
        self.canvas.config(width=self.model.width, height=self.model.height)
        self.clear()
        try:
            tmp = Image.new("RGBA", (self.model.width, self.model.height), (0,0,0,0))
            tmp.alpha_composite(self.model.image)
            self._tk_sig_preview = ImageTk.PhotoImage(tmp)
            self.canvas.create_image(0,0, image=self._tk_sig_preview, anchor="nw", tags="stroke")
        except Exception:
            pass

    def save_png(self):
        png_bytes, _ = self.get_signature_bytes_and_size()
        path = filedialog.asksaveasfilename(title="Save signature PNG", defaultextension=".png", filetypes=[("PNG image","*.png")])
        if not path:
            return
        try:
            with open(path, "wb") as f:
                f.write(png_bytes)
            messagebox.showinfo("Saved", f"Saved signature to:\n{path}")
        except Exception as e:
            messagebox.showerror("Save failed", f"{e}")

class MainApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE)
        self.geometry("1000x700")
        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        self.sig_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.sig_tab, text="1) Draw / Load Signature")
        self.drawer = SignatureDrawer(self.sig_tab)
        self.drawer.pack(fill="both", expand=False, padx=8, pady=8)
        self.pdf_tab = ttk.Frame(self.notebook)
        self.notebook.add(self.pdf_tab, text="2) Place on PDF & Export")
        self.preview = PDFPreview(self.pdf_tab)
        self.preview.pack(fill="both", expand=True, padx=8, pady=8)
        self.bottom = ttk.Frame(self.pdf_tab)
        self.bottom.pack(fill="x")
        self.btn_use_sig = ttk.Button(self.bottom, text="Use current signature", command=self.use_current_signature)
        self.btn_use_sig.pack(side="left")
        self.btn_export = ttk.Button(self.bottom, text="Export signed PDF…", command=self.export_pdf, state="disabled")
        self.btn_export.pack(side="right")
        self.status = ttk.Label(self.bottom, text="Draw or load your signature, then open a PDF and click to place.", anchor="w")
        self.status.pack(side="left", fill="x", expand=True, padx=(8,0))

    def use_current_signature(self):
        png_bytes, size = self.drawer.get_signature_bytes_and_size()
        self.preview.set_signature(png_bytes, size)
        self.status.config(text=f"Signature set ({size[0]}×{size[1]} px). Choose a spot on the page.")
        self.btn_export.config(state="normal")

    def export_pdf(self):
        if not self.preview.doc:
            messagebox.showwarning("No PDF", "Open a PDF first.")
            return
        if not self.preview.place_point:
            messagebox.showwarning("No placement", "Click on the page to choose where to place the signature.")
            return
        out = filedialog.asksaveasfilename(title="Save signed PDF", defaultextension=".pdf", filetypes=[("PDF file","*.pdf")])
        if not out:
            return
        try:
            path = self.preview.export_signed_pdf(out)
            messagebox.showinfo("Exported", f"Saved signed PDF to:\n{path}")
        except Exception as e:
            messagebox.showerror("Export failed", f"{e}")

def main():
    app = MainApp()
    app.mainloop()

if __name__ == "__main__":
    main()
