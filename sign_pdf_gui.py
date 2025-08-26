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
from datetime import date
from PIL import ImageFont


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
    """Shows a PDF page and lets you place a signature, today's date, or custom text (multiple per page)."""
    def __init__(self, master):
        super().__init__(master)
        self.doc = None
        self.pdf_path = None
        self.page_index = 0
        self.page_image = None  # PIL image of current page (rendered at render_zoom)
        self.photo = None       # Tk image
        self.render_zoom = 1.5  # render quality for page rasterization
        self.disp_scale = 1.0   # display fit scale
        self.sig_scale = 1.0    # slider scale for NEW placements

        # signature source (used when mode == "sig")
        self.signature_png = None
        self.signature_px_size = (0, 0)

        # placements per page:
        # {page_index: [ {"x_pts":..,"y_pts":..,"w_pts":..,"h_pts":..,"img_bytes": b"..."} , ... ]}
        self.placements = {}

        # --- UI ---
        self.topbar = ttk.Frame(self)
        self.topbar.pack(fill="x", pady=(0, 4))

        self.btn_open = ttk.Button(self.topbar, text="Open PDF…", command=self.open_pdf)
        self.btn_open.pack(side="left")

        nav = ttk.Frame(self.topbar)
        nav.pack(side="left", padx=(8, 8))
        self.btn_prev = ttk.Button(nav, text="◀", width=3, command=self.prev_page, state="disabled")
        self.btn_prev.pack(side="left")
        self.page_var = tk.IntVar(value=1)
        self.page_spin = ttk.Spinbox(nav, from_=1, to=1, width=5, textvariable=self.page_var,
                                     command=self.on_page_spin, state="disabled")
        self.page_spin.pack(side="left", padx=(4, 4))
        self.btn_next = ttk.Button(nav, text="▶", width=3, command=self.next_page, state="disabled")
        self.btn_next.pack(side="left")
        self.lbl_pages = ttk.Label(self.topbar, text="/ 0")
        self.lbl_pages.pack(side="left")

        ttk.Label(self.topbar, text="Placement scale (new items):").pack(side="left", padx=(12, 4))
        self.scale_var = tk.DoubleVar(value=1.0)
        self.scale_widget = ttk.Scale(self.topbar, from_=0.2, to=3.0, orient="horizontal",
                                      variable=self.scale_var, command=self.on_scale_change)
        self.scale_widget.pack(side="left", fill="x", expand=True, padx=(0, 8))

        # Modes: signature / date / custom text
        self.mode_var = tk.StringVar(value="sig")
        mode_box = ttk.Frame(self.topbar)
        mode_box.pack(side="left", padx=(8, 8))
        ttk.Label(mode_box, text="Placement:").pack(side="left", padx=(0, 4))
        ttk.Radiobutton(mode_box, text="Signature", value="sig",
                        variable=self.mode_var, command=self._on_mode_change).pack(side="left")
        ttk.Radiobutton(mode_box, text="Date (today)", value="date",
                        variable=self.mode_var, command=self._on_mode_change).pack(side="left")
        ttk.Radiobutton(mode_box, text="Custom text", value="text",
                        variable=self.mode_var, command=self._on_mode_change).pack(side="left")

        # Text entry (enabled only when mode == "text")
        self.text_var = tk.StringVar()
        self.txt_entry = ttk.Entry(mode_box, textvariable=self.text_var, width=28, state="disabled")
        self.txt_entry.pack(side="left", padx=(8, 0))
        self.txt_entry.insert(0, "Enter text…")

        self.btn_undo = ttk.Button(self.topbar, text="Undo last on page",
                                   command=self.undo_last, state="disabled")
        self.btn_undo.pack(side="right", padx=(4, 0))
        self.btn_clear_page = ttk.Button(self.topbar, text="Clear page placements",
                                         command=self.clear_page_placements, state="disabled")
        self.btn_clear_page.pack(side="right", padx=(4, 8))

        self.canvas = tk.Canvas(self, bg="#f5f5f5", highlightthickness=1,
                                highlightbackground="#ccc", cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.canvas.bind("<Button-1>", self.on_click)

    # --- PDF ops ---
    def open_pdf(self):
        path = filedialog.askopenfilename(title="Open PDF", filetypes=[("PDF files", "*.pdf")])
        if not path:
            return
        try:
            self.doc = fitz.open(path)
        except Exception as e:
            messagebox.showerror("Open PDF failed", f"{e}")
            return
        self.pdf_path = path
        self.page_index = 0
        self.placements.clear()
        self.page_spin.config(to=self.doc.page_count, state="normal")
        self.btn_prev.config(state="normal" if self.doc.page_count > 1 else "disabled")
        self.btn_next.config(state="normal" if self.doc.page_count > 1 else "disabled")
        self.page_var.set(1)
        self.lbl_pages.config(text=f"/ {self.doc.page_count}")
        self.render_current_page()
        self._update_page_controls()
        self.redraw()

    def next_page(self):
        if not self.doc:
            return
        if self.page_index < self.doc.page_count - 1:
            self.page_index += 1
            self.page_var.set(self.page_index + 1)
            self.render_current_page()
            self._update_page_controls()
            self.redraw()

    def prev_page(self):
        if not self.doc:
            return
        if self.page_index > 0:
            self.page_index -= 1
            self.page_var.set(self.page_index + 1)
            self.render_current_page()
            self._update_page_controls()
            self.redraw()

    def _update_page_controls(self):
        has = len(self.placements.get(self.page_index, [])) > 0
        self.btn_undo.config(state="normal" if has else "disabled")
        self.btn_clear_page.config(state="normal" if has else "disabled")

    def on_page_spin(self):
        if not self.doc:
            return
        idx = int(self.page_var.get()) - 1
        idx = max(0, min(idx, self.doc.page_count - 1))
        self.page_index = idx
        self.render_current_page()
        self._update_page_controls()
        self.redraw()

    def render_current_page(self):
        if not self.doc:
            return
        page = self.doc.load_page(self.page_index)
        mat = fitz.Matrix(self.render_zoom, self.render_zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        self.page_image = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)

    def on_scale_change(self, _evt=None):
        self.sig_scale = max(0.2, min(3.0, float(self.scale_var.get())))
        self.redraw()

    def _on_mode_change(self):
        # Enable text entry only in "text" mode
        if self.mode_var.get() == "text":
            self.txt_entry.config(state="normal")
            # Select text for quick overwrite
            self.txt_entry.selection_range(0, tk.END)
            self.txt_entry.focus_set()
        else:
            self.txt_entry.config(state="disabled")

    # --- Helpers to generate PNGs for date and custom text ---
    def _today_str(self) -> str:
        # DD-MMM-YYYY, month in caps (e.g., 26-AUG-2025)
        return date.today().strftime("%d-%b-%Y").upper()

    def _choose_font(self, pt=48):
        # Try common fonts; fall back to default
        for name in ("DejaVuSans.ttf", "arial.ttf", "Arial.ttf"):
            try:
                return ImageFont.truetype(name, pt)
            except Exception:
                pass
        return ImageFont.load_default()

    def _make_text_png(self, text: str, pt=48) -> tuple[bytes, tuple[int, int]]:
        """
        Render arbitrary (possibly multi-line) text to a transparent PNG with
        extra bottom/safety padding so nothing gets clipped after resampling.
        Returns (png_bytes, (w, h)).
        """
        if not text:
            text = " "

        font = self._choose_font(pt)

        # Split lines and measure widths/heights using robust metrics.
        lines = text.splitlines() or [" "]
        dtmp = ImageDraw.Draw(Image.new("RGBA", (1, 1), (0, 0, 0, 0)))

        widths = []
        heights = []
        for line in lines:
            # Prefer textlength for width; fall back to textbbox if not available
            try:
                w_line = int(dtmp.textlength(line, font=font))  # Pillow ≥ 8.0
            except Exception:
                bbox = dtmp.textbbox((0, 0), line, font=font)
                w_line = bbox[2] - bbox[0]
            bbox = dtmp.textbbox((0, 0), line, font=font)       # reliable for height
            h_line = bbox[3] - bbox[1]
            widths.append(w_line)
            heights.append(h_line)

        # Line metrics (ascent+descent) give a stable line height
        try:
            ascent, descent = font.getmetrics()
            line_height = max(ascent + descent, max(heights) if heights else 0)
        except Exception:
            line_height = max(heights) if heights else 0

        line_gap = max(6, int(0.25 * line_height))
        text_w = max(widths) if widths else 1
        text_h = line_height * len(lines) + line_gap * (len(lines) - 1)

        # Generous padding—extra on bottom to prevent visual clipping after scaling
        pad_x = max(8, int(0.08 * text_w))
        pad_y_top = max(8, int(0.08 * text_h))
        pad_y_bottom = max(12, int(0.20 * text_h))  # <-- key fix: more room at bottom

        canvas = Image.new(
            "RGBA",
            (text_w + pad_x * 2, text_h + pad_y_top + pad_y_bottom),
            (0, 0, 0, 0),
        )
        d = ImageDraw.Draw(canvas)

        # Draw lines at top-aligned positions (no baseline trickery needed)
        y = pad_y_top
        for i, line in enumerate(lines):
            d.text((pad_x, y), line, fill=(0, 0, 0, 255), font=font)
            y += line_height + (line_gap if i < len(lines) - 1 else 0)

        # Trim to content, then expand slightly to avoid any anti-aliased edge being shaved off
        bbox = canvas.getbbox() or (0, 0, 1, 1)
        expand_bottom = max(2, int(0.04 * (bbox[3] - bbox[1])))
        expand_right = max(2, int(0.02 * (bbox[2] - bbox[0])))
        x0 = max(0, bbox[0] - 2)
        y0 = max(0, bbox[1] - 2)
        x1 = min(canvas.width,  bbox[2] + expand_right)
        y1 = min(canvas.height, bbox[3] + expand_bottom)

        img = canvas.crop((x0, y0, x1, y1))
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue(), img.size


    def _make_date_png(self) -> tuple[bytes, tuple[int, int]]:
        return self._make_text_png(self._today_str(), pt=48)

    # --- Click to place ---
    def on_click(self, event):
        if not (self.doc and self.page_image):
            return

        # Decide which PNG we’re placing
        mode = self.mode_var.get()
        if mode == "sig":
            if not (self.signature_png and self.signature_px_size):
                messagebox.showwarning("No signature",
                                       "Click 'Use current signature' first, or switch to Date/Custom text.")
                return
            src_png = self.signature_png
            src_px_w, src_px_h = self.signature_px_size
        elif mode == "date":
            src_png, (src_px_w, src_px_h) = self._make_date_png()
        else:  # "text"
            txt = self.text_var.get().strip()
            if not txt or txt == "Enter text…":
                messagebox.showwarning("No text", "Type the text to place (then click on the page).")
                return
            src_png, (src_px_w, src_px_h) = self._make_text_png(txt, pt=48)

        # Compute placement rect in page points
        iw, ih = self.page_image.size
        disp_w = int(iw * self.disp_scale)
        disp_h = int(ih * self.disp_scale)
        x0 = (self.canvas.winfo_width() - disp_w) // 2
        y0 = (self.canvas.winfo_height() - disp_h) // 2

        page = self.doc.load_page(self.page_index)
        page_w, page_h = page.rect.width, page.rect.height

        # Size in page points, based on current slider scale
        w_pts = (src_px_w * self.sig_scale) / self.render_zoom
        h_pts = (src_px_h * self.sig_scale) / self.render_zoom

        # Click -> page points
        sx, sy = event.x, event.y
        sx = max(x0, min(sx, x0 + disp_w - 1))
        sy = max(y0, min(sy, y0 + disp_h - 1))
        page_x = (sx - x0) / (self.render_zoom * self.disp_scale)
        page_y = (sy - y0) / (self.render_zoom * self.disp_scale)

        # Constrain so the placement stays within the page
        page_x = max(0, min(page_x, page_w - w_pts))
        page_y = max(0, min(page_y, page_h - h_pts))

        self.placements.setdefault(self.page_index, []).append({
            "x_pts": page_x,
            "y_pts": page_y,
            "w_pts": w_pts,
            "h_pts": h_pts,
            "img_bytes": src_png,
        })

        self._update_page_controls()
        self.redraw()

    # --- Page placement management ---
    def clear_page_placements(self):
        if self.page_index in self.placements:
            del self.placements[self.page_index]
        self._update_page_controls()
        self.redraw()

    def undo_last(self):
        arr = self.placements.get(self.page_index, [])
        if arr:
            arr.pop()
            if not arr:
                del self.placements[self.page_index]
        self._update_page_controls()
        self.redraw()

    # --- Signature injection ---
    def set_signature(self, signature_png_bytes, signature_px_size):
        self.signature_png = signature_png_bytes
        self.signature_px_size = signature_px_size
        self.redraw()

    # --- Drawing ---
    def compute_disp_scale(self):
        if not self.page_image:
            return 1.0
        cw = max(1, self.canvas.winfo_width() - 16)
        ch = max(1, self.canvas.winfo_height() - 16)
        iw, ih = self.page_image.size
        return min(cw / iw, ch / ih, 1.0)

    def redraw(self):
        self.canvas.delete("all")
        if not self.page_image:
            self.canvas.create_text(self.canvas.winfo_width() // 2,
                                    self.canvas.winfo_height() // 2,
                                    text="Open a PDF to begin…", fill="#666")
            return

        self.disp_scale = self.compute_disp_scale()
        iw, ih = self.page_image.size
        disp_w = int(iw * self.disp_scale)
        disp_h = int(ih * self.disp_scale)
        img_disp = self.page_image.resize((disp_w, disp_h), Image.BILINEAR)
        self.photo = ImageTk.PhotoImage(img_disp)
        x0 = (self.canvas.winfo_width() - disp_w) // 2
        y0 = (self.canvas.winfo_height() - disp_h) // 2
        self.canvas.create_image(x0, y0, image=self.photo, anchor="nw")
        self.canvas.create_rectangle(x0, y0, x0 + disp_w, y0 + disp_h, outline="#aaa")

        # Draw all placements for current page
        if hasattr(self, "_img_cache"):
            self._img_cache.clear()
        else:
            self._img_cache = []
        for pl in self.placements.get(self.page_index, []):
            w_screen = int(pl["w_pts"] * self.render_zoom * self.disp_scale)
            h_screen = int(pl["h_pts"] * self.render_zoom * self.disp_scale)
            if w_screen < 1 or h_screen < 1:
                continue
            try:
                img = Image.open(io.BytesIO(pl["img_bytes"])).convert("RGBA")
                prev = img.resize((w_screen, h_screen), Image.LANCZOS)
                imgtk = ImageTk.PhotoImage(prev)
                self._img_cache.append(imgtk)
            except Exception:
                imgtk = None
            sx = int(x0 + pl["x_pts"] * self.render_zoom * self.disp_scale)
            sy = int(y0 + pl["y_pts"] * self.render_zoom * self.disp_scale)
            if imgtk:
                self.canvas.create_image(sx, sy, image=imgtk, anchor="nw")
            self.canvas.create_rectangle(sx, sy, sx + w_screen, sy + h_screen, outline="#0a84ff")

    # --- Export ---
    def export_signed_pdf(self, out_path):
        if not self.doc:
            raise RuntimeError("No PDF open.")
        if not any(self.placements.values()):
            raise RuntimeError("No placements to export. Click on pages to place items first.")
        doc = fitz.open(self.pdf_path) if self.pdf_path else self.doc
        total = 0
        for pidx, lst in self.placements.items():
            if not lst:
                continue
            page = doc.load_page(pidx)
            for pl in lst:
                rect = fitz.Rect(pl["x_pts"], pl["y_pts"],
                                 pl["x_pts"] + pl["w_pts"], pl["y_pts"] + pl["h_pts"])
                page.insert_image(rect, stream=pl["img_bytes"], keep_proportion=False, overlay=True)
                total += 1
        doc.save(out_path)
        if doc is not self.doc:
            doc.close()
        return out_path, total

class SignatureDrawer(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        self.model = SignatureModel()
        self.prev = None
        self.stroke_var = tk.IntVar(value=STROKE_WIDTH_DEFAULT)
        self.ink_color = (0,0,0,255)
        self._tk_sig_preview = None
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
        self._draw_model_preview()

    def _draw_checkerboard(self):
        self.canvas.delete("bg")
        size = 12
        w = self.model.width
        h = self.model.height
        for y in range(0, h, size):
            for x in range(0, w, size):
                color = "#f0f0f0" if (x//size + y//size) % 2 == 0 else "#ffffff"
                self.canvas.create_rectangle(x, y, x+size, y+size, fill=color, outline="", tags="bg")

    def _draw_model_preview(self):
        self.canvas.delete("sig")
        tmp = Image.new("RGBA", (self.model.width, self.model.height), (0,0,0,0))
        tmp.alpha_composite(self.model.image)
        self._tk_sig_preview = ImageTk.PhotoImage(tmp)
        self.canvas.create_image(0, 0, image=self._tk_sig_preview, anchor="nw", tags="sig")

    def clear(self):
        self.model.clear()
        self._draw_checkerboard()
        self.canvas.delete("stroke")
        self._draw_model_preview()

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
        self._draw_model_preview()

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
        self._draw_checkerboard()
        self._draw_model_preview()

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
        self.geometry("1100x750")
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
        self.status = ttk.Label(self.bottom, text="Draw or load your signature, then open a PDF and click on any page to place.", anchor="w")
        self.status.pack(side="left", fill="x", expand=True, padx=(8,0))

    def use_current_signature(self):
        png_bytes, size = self.drawer.get_signature_bytes_and_size()
        self.preview.set_signature(png_bytes, size)
        self.status.config(text=f"Signature set ({size[0]}×{size[1]} px). Click on pages to add placements. Scale applies to new placements.")
        self.btn_export.config(state="normal")

    def export_pdf(self):
        if not self.preview.doc:
            messagebox.showwarning("No PDF", "Open a PDF first.")
            return
        if not any(self.preview.placements.values()):
            messagebox.showwarning("No placements", "Click on any pages to place the signature first.")
            return
        out = filedialog.asksaveasfilename(title="Save signed PDF", defaultextension=".pdf", filetypes=[("PDF file","*.pdf")])
        if not out:
            return
        try:
            path, count = self.preview.export_signed_pdf(out)
            messagebox.showinfo("Exported", f"Saved signed PDF to:\n{path}\n\nPlacements inserted: {count}")
        except Exception as e:
            messagebox.showerror("Export failed", f"{e}")

def main():
    app = MainApp()
    app.mainloop()

if __name__ == "__main__":
    main()