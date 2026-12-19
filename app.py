"""Windows GUI application for EventPhotoStudio (Batch Optimizer & Collage Maker)."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any

import customtkinter as ctk
from PIL import Image, ImageTk

from image_engine import (
    ASPECT_PRESETS,
    COLLAGE_LAYOUTS,
    SUPPORTED_EXTENSIONS,
    OptimizeResult,
    PhotoAdjust,
    collect_images_in_folder,
    get_collage_cell_rects,
    load_image_rgb,
    optimize_batch,
    render_collage,
    save_jpg_under_limit,
)

BG_COLORS: dict[str, tuple[int, int, int]] = {
    "White (#FFFFFF)": (255, 255, 255),
    "Light Gray (#F3F4F6)": (243, 244, 246),
    "Black (#111111)": (17, 17, 17),
    "Dark Slate (#1E293B)": (30, 41, 59),
}

MAX_EDGE_OPTIONS: dict[str, int | None] = {
    "2560 px (Recommended)": 2560,
    "2048 px (Web Standard)": 2048,
    "3840 px (4K)": 3840,
    "Original Size": None,
}


def format_kb(num_bytes: int) -> str:
    """Format byte count as human-readable KB or MB."""
    kb = num_bytes / 1024.0
    if kb >= 1024:
        return f"{kb / 1024.0:.2f} MB"
    return f"{kb:.1f} KB"


class BatchOptimizerTab(ctk.CTkFrame):
    """Tab 1: Batch convert HEIC/JPG/PNG photos to < 1 MB web-ready JPEGs."""

    def __init__(self, master: Any) -> None:
        super().__init__(master, fg_color="transparent")
        self.files: list[Path] = []
        self.cancel_event = threading.Event()
        self.worker_thread: threading.Thread | None = None
        self.last_output_dir: Path | None = None

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        self._build_ui()

    def _build_ui(self) -> None:
        # Row 0: Input selection bar
        top_bar = ctk.CTkFrame(self)
        top_bar.grid(row=0, column=0, sticky="ew", padx=10, pady=(10, 6))
        top_bar.grid_columnconfigure(4, weight=1)

        ctk.CTkButton(top_bar, text="+ Add Photos", command=self._add_files, width=120).grid(
            row=0, column=0, padx=(10, 6), pady=10
        )
        ctk.CTkButton(top_bar, text="+ Add Folder", command=self._add_folder, width=120).grid(
            row=0, column=1, padx=6, pady=10
        )
        self.recursive_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            top_bar, text="Include subfolders", variable=self.recursive_var
        ).grid(row=0, column=2, padx=10, pady=10)

        ctk.CTkButton(
            top_bar,
            text="Clear List",
            command=self._clear_files,
            fg_color="transparent",
            border_width=1,
            text_color=("gray10", "gray90"),
            width=95,
        ).grid(row=0, column=3, padx=6, pady=10)

        self.count_label = ctk.CTkLabel(
            top_bar, text="0 photos queued", font=ctk.CTkFont(weight="bold")
        )
        self.count_label.grid(row=0, column=4, sticky="e", padx=14, pady=10)

        # Row 1: Settings card
        settings = ctk.CTkFrame(self)
        settings.grid(row=1, column=0, sticky="ew", padx=10, pady=6)
        settings.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(settings, text="Output Folder:").grid(
            row=0, column=0, sticky="w", padx=(12, 8), pady=(10, 6)
        )
        self.out_dir_var = ctk.StringVar(value="")
        ctk.CTkEntry(
            settings,
            textvariable=self.out_dir_var,
            placeholder_text="Auto: <source folder>/web_ready_jpg",
        ).grid(row=0, column=1, columnspan=3, sticky="ew", padx=6, pady=(10, 6))
        ctk.CTkButton(settings, text="Browse...", command=self._choose_output_dir, width=90).grid(
            row=0, column=4, padx=(6, 12), pady=(10, 6)
        )

        ctk.CTkLabel(settings, text="Max Size (KB):").grid(
            row=1, column=0, sticky="w", padx=(12, 8), pady=(6, 10)
        )
        self.max_kb_var = ctk.StringVar(value="950")
        ctk.CTkEntry(settings, textvariable=self.max_kb_var, width=90).grid(
            row=1, column=1, sticky="w", padx=6, pady=(6, 10)
        )

        ctk.CTkLabel(settings, text="Max Long Edge:").grid(
            row=1, column=2, sticky="e", padx=(12, 8), pady=(6, 10)
        )
        self.max_edge_var = ctk.StringVar(value="2560 px (Recommended)")
        ctk.CTkOptionMenu(
            settings, variable=self.max_edge_var, values=list(MAX_EDGE_OPTIONS.keys()), width=200
        ).grid(row=1, column=3, sticky="w", padx=6, pady=(6, 10))

        self.overwrite_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            settings, text="Overwrite existing", variable=self.overwrite_var
        ).grid(row=1, column=4, sticky="w", padx=(6, 12), pady=(6, 10))

        # Row 2: Log / queue view
        self.log_box = ctk.CTkTextbox(self, wrap="none", font=ctk.CTkFont(family="Consolas", size=12))
        self.log_box.grid(row=2, column=0, sticky="nsew", padx=10, pady=6)
        self._append_log(
            "Add .HEIC (iPhone) or .JPG/.PNG (DSLR) photos above, then click 'Optimize All to JPG'.\n"
            "Target is set to 950 KB by default so every file stays safely under 1 MB (1024 KB)."
        )

        # Row 3: Action & progress bar
        bottom = ctk.CTkFrame(self)
        bottom.grid(row=3, column=0, sticky="ew", padx=10, pady=(6, 10))
        bottom.grid_columnconfigure(1, weight=1)

        self.start_btn = ctk.CTkButton(
            bottom,
            text="Optimize All to JPG",
            command=self._start_batch,
            height=38,
            font=ctk.CTkFont(weight="bold"),
        )
        self.start_btn.grid(row=0, column=0, padx=(10, 6), pady=10)

        self.progress = ctk.CTkProgressBar(bottom)
        self.progress.set(0)
        self.progress.grid(row=0, column=1, sticky="ew", padx=10, pady=10)

        self.status_label = ctk.CTkLabel(bottom, text="Ready", width=160, anchor="w")
        self.status_label.grid(row=0, column=2, padx=6, pady=10)

        self.stop_btn = ctk.CTkButton(
            bottom,
            text="Stop",
            command=self._stop_batch,
            state="disabled",
            fg_color="#B91C1C",
            hover_color="#991B1B",
            width=75,
        )
        self.stop_btn.grid(row=0, column=3, padx=6, pady=10)

        self.open_out_btn = ctk.CTkButton(
            bottom,
            text="Open Folder",
            command=self._open_output_folder,
            state="disabled",
            width=105,
        )
        self.open_out_btn.grid(row=0, column=4, padx=(6, 10), pady=10)

    def _append_log(self, text: str) -> None:
        self.log_box.configure(state="normal")
        self.log_box.insert("end", text + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _add_files(self) -> None:
        ext_pattern = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_EXTENSIONS))
        paths = filedialog.askopenfilenames(
            title="Select Photos",
            filetypes=[("Image Files", ext_pattern), ("All Files", "*.*")],
        )
        if not paths:
            return
        self._queue_paths([Path(p) for p in paths])

    def _add_folder(self) -> None:
        folder = filedialog.askdirectory(title="Select Photo Folder")
        if not folder:
            return
        found = collect_images_in_folder(folder, recursive=self.recursive_var.get())
        if not found:
            messagebox.showinfo("No Photos Found", "No supported image files were found in that folder.")
            return
        self._queue_paths(found)

    def _queue_paths(self, new_paths: list[Path]) -> None:
        existing = {p.resolve() for p in self.files}
        added = 0
        for p in new_paths:
            if p.suffix.lower() in SUPPORTED_EXTENSIONS and p.resolve() not in existing:
                self.files.append(p)
                existing.add(p.resolve())
                added += 1
        self.count_label.configure(text=f"{len(self.files)} photo(s) queued")
        if added:
            self._append_log(f"+ Added {added} photo(s). Total queued: {len(self.files)}")

    def _clear_files(self) -> None:
        self.files.clear()
        self.count_label.configure(text="0 photos queued")
        self._clear_log()
        self.progress.set(0)
        self.status_label.configure(text="Ready")

    def _choose_output_dir(self) -> None:
        folder = filedialog.askdirectory(title="Select Output Folder")
        if folder:
            self.out_dir_var.set(folder)

    def _open_output_folder(self) -> None:
        if self.last_output_dir and self.last_output_dir.exists():
            if sys.platform == "win32":
                os.startfile(str(self.last_output_dir))
            elif sys.platform == "darwin":
                subprocess.run(["open", str(self.last_output_dir)], check=False)
            else:
                subprocess.run(["xdg-open", str(self.last_output_dir)], check=False)

    def _start_batch(self) -> None:
        if not self.files:
            messagebox.showwarning("No Photos", "Please add photos or a folder first.")
            return
        try:
            max_kb = float(self.max_kb_var.get().strip())
            if max_kb <= 50:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid Size", "Max Size (KB) must be a number greater than 50.")
            return

        out_text = self.out_dir_var.get().strip()
        out_dir = Path(out_text) if out_text else (self.files[0].parent / "web_ready_jpg")
        self.last_output_dir = out_dir

        max_bytes = int(max_kb * 1024)
        max_edge = MAX_EDGE_OPTIONS[self.max_edge_var.get()]
        overwrite = self.overwrite_var.get()

        self.cancel_event.clear()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.open_out_btn.configure(state="disabled")
        self.progress.set(0)
        self._clear_log()
        self._append_log(f"Starting batch optimization -> {out_dir}")
        self._append_log(f"Target: <= {max_kb:.0f} KB | Max Edge: {max_edge or 'Original'}\n")

        files_snapshot = list(self.files)

        def on_progress(idx: int, total: int, src: Path, outcome: OptimizeResult | Exception) -> None:
            def ui_update() -> None:
                self.progress.set(idx / total)
                self.status_label.configure(text=f"{idx} / {total} processed")
                if isinstance(outcome, Exception):
                    self._append_log(f"[ERROR] {src.name}: {outcome}")
                else:
                    self._append_log(
                        f"[OK] {src.name} -> {outcome.output_path.name} | "
                        f"{format_kb(outcome.original_bytes)} -> {format_kb(outcome.final_bytes)} | "
                        f"{outcome.width}x{outcome.height} | Q={outcome.quality}"
                    )

            self.after(0, ui_update)

        def worker() -> None:
            results = optimize_batch(
                files_snapshot,
                out_dir,
                max_bytes=max_bytes,
                max_edge=max_edge,
                overwrite=overwrite,
                cancel_event=self.cancel_event,
                progress_cb=on_progress,
            )

            def finish() -> None:
                self.start_btn.configure(state="normal")
                self.stop_btn.configure(state="disabled")
                self.open_out_btn.configure(state="normal")
                total_in = sum(r.original_bytes for r in results)
                total_out = sum(r.final_bytes for r in results)
                status = "Stopped" if self.cancel_event.is_set() else "Done"
                self.status_label.configure(text=f"{status}: {len(results)}/{len(files_snapshot)} saved")
                self._append_log(
                    f"\n=== {status}: {len(results)} file(s) saved | "
                    f"Total: {format_kb(total_in)} -> {format_kb(total_out)} ==="
                )

            self.after(0, finish)

        self.worker_thread = threading.Thread(target=worker, daemon=True)
        self.worker_thread.start()

    def _stop_batch(self) -> None:
        self.cancel_event.set()
        self.status_label.configure(text="Stopping...")


class CollageMakerTab(ctk.CTkFrame):
    """Tab 2: Create 2, 3, or 4-photo collages with live preview, pan/zoom, and < 1 MB JPG export."""

    def __init__(self, master: Any) -> None:
        super().__init__(master, fg_color="transparent")
        self.photo_paths: list[Path] = []
        self.adjustments: list[PhotoAdjust] = []
        self.loaded_cache: dict[Path, Image.Image] = {}
        self.preview_photo_image: ImageTk.PhotoImage | None = None
        self.preview_rects: list[tuple[int, int, int, int]] = []
        self.preview_size: tuple[int, int] = (640, 480)
        self.preview_origin: tuple[int, int] = (0, 0)
        self.selected_idx: int | None = None
        self._drag_start: tuple[int, int] | None = None
        self._drag_start_offset: tuple[float, float] = (0.5, 0.5)
        self.layout_label_to_key: dict[str, str] = {}

        self.grid_columnconfigure(0, weight=0)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._build_ui()

    def _build_ui(self) -> None:
        # Left panel: controls
        controls = ctk.CTkScrollableFrame(self, width=340)
        controls.grid(row=0, column=0, sticky="ns", padx=(10, 6), pady=10)

        ctk.CTkLabel(
            controls, text="1. Photos (2 to 4)", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w", padx=10, pady=(8, 4))

        btn_row = ctk.CTkFrame(controls, fg_color="transparent")
        btn_row.pack(fill="x", padx=10, pady=4)
        ctk.CTkButton(btn_row, text="+ Add Photos", command=self._add_photos, width=140).pack(
            side="left", padx=(0, 6)
        )
        ctk.CTkButton(
            btn_row,
            text="Clear",
            command=self._clear_photos,
            fg_color="transparent",
            border_width=1,
            text_color=("gray10", "gray90"),
            width=80,
        ).pack(side="left")

        self.listbox = tk.Listbox(
            controls,
            height=5,
            activestyle="none",
            selectmode="single",
            bg="#1F2937",
            fg="#F9FAFB",
            selectbackground="#2563EB",
            relief="flat",
            font=("Segoe UI", 10),
        )
        self.listbox.pack(fill="x", padx=10, pady=6)
        self.listbox.bind("<<ListboxSelect>>", self._on_listbox_select)

        order_row = ctk.CTkFrame(controls, fg_color="transparent")
        order_row.pack(fill="x", padx=10, pady=(0, 10))
        ctk.CTkButton(order_row, text="Move Up", command=lambda: self._move(-1), width=95).pack(
            side="left", padx=(0, 6)
        )
        ctk.CTkButton(order_row, text="Move Down", command=lambda: self._move(1), width=95).pack(
            side="left", padx=(0, 6)
        )
        ctk.CTkButton(
            order_row,
            text="Remove",
            command=self._remove_selected,
            fg_color="#B91C1C",
            hover_color="#991B1B",
            width=80,
        ).pack(side="left")

        # Layout
        ctk.CTkLabel(
            controls, text="2. Layout & Style", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w", padx=10, pady=(6, 4))

        ctk.CTkLabel(controls, text="Layout Template:").pack(anchor="w", padx=10, pady=(4, 0))
        self.layout_var = ctk.StringVar(value="Add 2–4 photos first")
        self.layout_menu = ctk.CTkOptionMenu(
            controls,
            variable=self.layout_var,
            values=["Add 2–4 photos first"],
            command=lambda _: self._update_preview(),
        )
        self.layout_menu.pack(fill="x", padx=10, pady=(2, 8))

        ctk.CTkLabel(controls, text="Canvas Aspect Ratio:").pack(anchor="w", padx=10, pady=(2, 0))
        self.aspect_var = ctk.StringVar(value="4:3 Landscape (2400×1800)")
        ctk.CTkOptionMenu(
            controls,
            variable=self.aspect_var,
            values=list(ASPECT_PRESETS.keys()),
            command=lambda _: self._update_preview(),
        ).pack(fill="x", padx=10, pady=(2, 8))

        ctk.CTkLabel(controls, text="Background Color:").pack(anchor="w", padx=10, pady=(2, 0))
        self.bg_var = ctk.StringVar(value="White (#FFFFFF)")
        self.bg_menu = ctk.CTkOptionMenu(
            controls,
            variable=self.bg_var,
            values=list(BG_COLORS.keys()),
            command=lambda _: self._update_preview(),
        )
        self.bg_menu.pack(fill="x", padx=10, pady=(2, 8))

        self.no_border_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            controls,
            text="No Border (Edge-to-Edge)",
            variable=self.no_border_var,
            command=self._on_no_border_toggle,
        ).pack(anchor="w", padx=10, pady=(2, 8))

        self.gap_label = ctk.CTkLabel(controls, text="Spacing / Border: 24 px")
        self.gap_label.pack(anchor="w", padx=10, pady=(2, 0))
        self.gap_slider = ctk.CTkSlider(
            controls, from_=0, to=60, number_of_steps=30, command=self._on_gap_change
        )
        self.gap_slider.set(24)
        self.gap_slider.pack(fill="x", padx=10, pady=(2, 8))

        self.radius_label = ctk.CTkLabel(controls, text="Rounded Corners: 0 px")
        self.radius_label.pack(anchor="w", padx=10, pady=(2, 0))
        self.radius_slider = ctk.CTkSlider(
            controls, from_=0, to=40, number_of_steps=20, command=self._on_radius_change
        )
        self.radius_slider.set(0)
        self.radius_slider.pack(fill="x", padx=10, pady=(2, 10))

        # Photo framing / reposition controls
        ctk.CTkLabel(
            controls, text="3. Adjust Selected Photo", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w", padx=10, pady=(4, 2))
        self.selected_photo_label = ctk.CTkLabel(
            controls,
            text="Click a photo in the preview to adjust.\nDrag to reposition • Scroll to zoom.",
            justify="left",
            text_color="gray70",
        )
        self.selected_photo_label.pack(anchor="w", padx=10, pady=(0, 6))

        self.zoom_label = ctk.CTkLabel(controls, text="Zoom: 1.00×")
        self.zoom_label.pack(anchor="w", padx=10, pady=(2, 0))
        self.zoom_slider = ctk.CTkSlider(
            controls, from_=1.0, to=3.0, number_of_steps=40, command=self._on_zoom_change
        )
        self.zoom_slider.set(1.0)
        self.zoom_slider.pack(fill="x", padx=10, pady=(2, 6))

        ctk.CTkButton(
            controls,
            text="Reset Photo Position",
            command=self._reset_selected_adjust,
            fg_color="transparent",
            border_width=1,
            text_color=("gray10", "gray90"),
        ).pack(fill="x", padx=10, pady=(0, 10))

        # Export
        ctk.CTkLabel(
            controls, text="4. Export (< 1 MB JPG)", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w", padx=10, pady=(6, 4))

        size_row = ctk.CTkFrame(controls, fg_color="transparent")
        size_row.pack(fill="x", padx=10, pady=4)
        ctk.CTkLabel(size_row, text="Max Size (KB):").pack(side="left", padx=(0, 8))
        self.collage_kb_var = ctk.StringVar(value="950")
        ctk.CTkEntry(size_row, textvariable=self.collage_kb_var, width=90).pack(side="left")

        self.export_btn = ctk.CTkButton(
            controls,
            text="Export Collage as JPG",
            command=self._export_collage,
            height=40,
            font=ctk.CTkFont(weight="bold"),
        )
        self.export_btn.pack(fill="x", padx=10, pady=(10, 6))

        self.export_status = ctk.CTkLabel(controls, text="", wraplength=300, justify="left")
        self.export_status.pack(anchor="w", padx=10, pady=(2, 10))

        # Right panel: interactive live preview canvas
        preview_frame = ctk.CTkFrame(self)
        preview_frame.grid(row=0, column=1, sticky="nsew", padx=(6, 10), pady=10)
        preview_frame.grid_rowconfigure(0, weight=1)
        preview_frame.grid_columnconfigure(0, weight=1)

        self.preview_canvas = tk.Canvas(
            preview_frame,
            bg="#1A1A1A",
            highlightthickness=0,
            cursor="hand2",
        )
        self.preview_canvas.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        self.preview_canvas.bind("<Configure>", lambda _: self._update_preview())
        self.preview_canvas.bind("<ButtonPress-1>", self._on_canvas_press)
        self.preview_canvas.bind("<B1-Motion>", self._on_canvas_drag)
        self.preview_canvas.bind("<ButtonRelease-1>", self._on_canvas_release)
        self.preview_canvas.bind("<MouseWheel>", self._on_canvas_wheel)

    def _on_no_border_toggle(self) -> None:
        disabled = self.no_border_var.get()
        state = "disabled" if disabled else "normal"
        self.gap_slider.configure(state=state)
        self.radius_slider.configure(state=state)
        self.bg_menu.configure(state=state)
        self._update_preview()

    def _on_gap_change(self, val: float) -> None:
        self.gap_label.configure(text=f"Spacing / Border: {int(round(val))} px")
        self._update_preview()

    def _on_radius_change(self, val: float) -> None:
        self.radius_label.configure(text=f"Rounded Corners: {int(round(val))} px")
        self._update_preview()

    def _on_zoom_change(self, val: float) -> None:
        self.zoom_label.configure(text=f"Zoom: {val:.2f}×")
        if self.selected_idx is not None and 0 <= self.selected_idx < len(self.adjustments):
            self.adjustments[self.selected_idx].zoom = float(val)
            self._update_preview()

    def _reset_selected_adjust(self) -> None:
        if self.selected_idx is not None and 0 <= self.selected_idx < len(self.adjustments):
            self.adjustments[self.selected_idx] = PhotoAdjust()
            self.zoom_slider.set(1.0)
            self.zoom_label.configure(text="Zoom: 1.00×")
            self._update_preview()

    def _on_listbox_select(self, _event: Any = None) -> None:
        sel = self.listbox.curselection()
        if sel:
            self._select_slot(sel[0], update_listbox=False)

    def _select_slot(self, idx: int | None, update_listbox: bool = True) -> None:
        if idx is None or not (0 <= idx < len(self.photo_paths)):
            self.selected_idx = None
            self.selected_photo_label.configure(
                text="Click a photo in the preview to adjust.\nDrag to reposition • Scroll to zoom."
            )
            self.zoom_slider.set(1.0)
            self.zoom_label.configure(text="Zoom: 1.00×")
            return

        self.selected_idx = idx
        if update_listbox:
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(idx)
        adj = self.adjustments[idx]
        self.zoom_slider.set(adj.zoom)
        self.zoom_label.configure(text=f"Zoom: {adj.zoom:.2f}×")
        self.selected_photo_label.configure(
            text=f"Selected #{idx + 1}: {self.photo_paths[idx].name}\nDrag in preview to pan • Scroll to zoom."
        )
        self._update_preview()

    def _hit_test_slot(self, canvas_x: int, canvas_y: int) -> int | None:
        ox, oy = self.preview_origin
        px, py = canvas_x - ox, canvas_y - oy
        for i, (x0, y0, x1, y1) in enumerate(self.preview_rects):
            if x0 <= px <= x1 and y0 <= py <= y1:
                return i
        return None

    def _on_canvas_press(self, event: tk.Event) -> None:
        idx = self._hit_test_slot(event.x, event.y)
        if idx is None:
            return
        self._select_slot(idx)
        self._drag_start = (event.x, event.y)
        adj = self.adjustments[idx]
        self._drag_start_offset = (adj.offset_x, adj.offset_y)
        self.preview_canvas.configure(cursor="fleur")

    def _on_canvas_drag(self, event: tk.Event) -> None:
        if self._drag_start is None or self.selected_idx is None:
            return
        idx = self.selected_idx
        if idx >= len(self.preview_rects) or idx >= len(self.photo_paths):
            return

        x0, y0, x1, y1 = self.preview_rects[idx]
        cell_w, cell_h = max(1, x1 - x0), max(1, y1 - y0)
        src_w, src_h = self.loaded_cache[self.photo_paths[idx]].size
        adj = self.adjustments[idx]

        base_scale = max(cell_w / float(src_w), cell_h / float(src_h))
        scale = base_scale * max(1.0, adj.zoom)
        scaled_w = src_w * scale
        scaled_h = src_h * scale
        slack_x = scaled_w - cell_w
        slack_y = scaled_h - cell_h

        dx = event.x - self._drag_start[0]
        dy = event.y - self._drag_start[1]

        new_ox = self._drag_start_offset[0] - (dx / slack_x if slack_x > 1.0 else 0.0)
        new_oy = self._drag_start_offset[1] - (dy / slack_y if slack_y > 1.0 else 0.0)
        adj.offset_x = min(1.0, max(0.0, new_ox))
        adj.offset_y = min(1.0, max(0.0, new_oy))
        self._update_preview()

    def _on_canvas_release(self, _event: tk.Event) -> None:
        self._drag_start = None
        self.preview_canvas.configure(cursor="hand2")

    def _on_canvas_wheel(self, event: tk.Event) -> None:
        idx = self._hit_test_slot(event.x, event.y)
        if idx is None:
            idx = self.selected_idx
        if idx is None or idx >= len(self.adjustments):
            return
        if idx != self.selected_idx:
            self._select_slot(idx)
        step = 0.1 if event.delta > 0 else -0.1
        new_zoom = min(3.0, max(1.0, self.adjustments[idx].zoom + step))
        self.adjustments[idx].zoom = round(new_zoom, 2)
        self.zoom_slider.set(self.adjustments[idx].zoom)
        self.zoom_label.configure(text=f"Zoom: {self.adjustments[idx].zoom:.2f}×")
        self._update_preview()

    def _add_photos(self) -> None:
        if len(self.photo_paths) >= 4:
            messagebox.showinfo("Limit Reached", "Collages support a maximum of 4 photos.")
            return
        ext_pattern = " ".join(f"*{ext}" for ext in sorted(SUPPORTED_EXTENSIONS))
        paths = filedialog.askopenfilenames(
            title="Select 2 to 4 Photos for Collage",
            filetypes=[("Image Files", ext_pattern), ("All Files", "*.*")],
        )
        if not paths:
            return
        for raw in paths:
            if len(self.photo_paths) >= 4:
                messagebox.showinfo("Limit Reached", "Only the first 4 photos were kept.")
                break
            p = Path(raw)
            if p not in self.loaded_cache:
                try:
                    self.loaded_cache[p] = load_image_rgb(p)
                except Exception as exc:
                    messagebox.showerror("Load Error", f"Could not load {p.name}:\n{exc}")
                    continue
            self.photo_paths.append(p)
            self.adjustments.append(PhotoAdjust())
        self._refresh_listbox_and_layouts(select_idx=0 if self.photo_paths else None)

    def _clear_photos(self) -> None:
        self.photo_paths.clear()
        self.adjustments.clear()
        self._select_slot(None)
        self._refresh_listbox_and_layouts()

    def _remove_selected(self) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        self.photo_paths.pop(idx)
        self.adjustments.pop(idx)
        next_idx = min(idx, len(self.photo_paths) - 1) if self.photo_paths else None
        self._refresh_listbox_and_layouts(select_idx=next_idx)

    def _move(self, delta: int) -> None:
        sel = self.listbox.curselection()
        if not sel:
            return
        idx = sel[0]
        new_idx = idx + delta
        if 0 <= new_idx < len(self.photo_paths):
            self.photo_paths[idx], self.photo_paths[new_idx] = (
                self.photo_paths[new_idx],
                self.photo_paths[idx],
            )
            self.adjustments[idx], self.adjustments[new_idx] = (
                self.adjustments[new_idx],
                self.adjustments[idx],
            )
            self._refresh_listbox_and_layouts(select_idx=new_idx)

    def _refresh_listbox_and_layouts(self, select_idx: int | None = None) -> None:
        self.listbox.delete(0, "end")
        for i, p in enumerate(self.photo_paths, start=1):
            self.listbox.insert("end", f"{i}. {p.name}")

        count = len(self.photo_paths)
        if count in COLLAGE_LAYOUTS:
            layouts = COLLAGE_LAYOUTS[count]
            self.layout_label_to_key = {label: key for key, (label, _) in layouts.items()}
            labels = list(self.layout_label_to_key.keys())
            self.layout_menu.configure(values=labels)
            if self.layout_var.get() not in labels:
                self.layout_var.set(labels[0])
        else:
            self.layout_label_to_key = {}
            self.layout_menu.configure(values=["Add 2–4 photos first"])
            self.layout_var.set("Add 2–4 photos first")

        self._select_slot(select_idx)

    def _effective_gap_radius(self) -> tuple[int, int]:
        if self.no_border_var.get():
            return 0, 0
        return int(round(self.gap_slider.get())), int(round(self.radius_slider.get()))

    def _update_preview(self) -> None:
        self.preview_canvas.delete("all")
        cw = max(200, self.preview_canvas.winfo_width())
        ch = max(200, self.preview_canvas.winfo_height())

        count = len(self.photo_paths)
        if count not in COLLAGE_LAYOUTS:
            self.preview_photo_image = None
            self.preview_rects = []
            self.preview_canvas.create_text(
                cw // 2,
                ch // 2,
                text="Add 2, 3, or 4 photos on the left to preview your collage.",
                fill="#9CA3AF",
                font=("Segoe UI", 12),
            )
            return

        layout_key = self.layout_label_to_key.get(
            self.layout_var.get(), next(iter(COLLAGE_LAYOUTS[count]))
        )
        full_w, full_h = ASPECT_PRESETS[self.aspect_var.get()]
        scale = min((cw - 24) / float(full_w), (ch - 24) / float(full_h))
        scale = max(0.1, min(scale, 1.0))
        prev_size = (max(100, int(full_w * scale)), max(100, int(full_h * scale)))
        self.preview_size = prev_size

        raw_gap, raw_radius = self._effective_gap_radius()
        gap = int(round(raw_gap * scale))
        radius = int(round(raw_radius * scale))
        bg = BG_COLORS[self.bg_var.get()]
        imgs = [self.loaded_cache[p] for p in self.photo_paths]

        self.preview_rects = get_collage_cell_rects(count, layout_key, prev_size, gap)
        rendered = render_collage(
            self.photo_paths,
            layout_key=layout_key,
            canvas_size=prev_size,
            gap=gap,
            bg_color=bg,
            corner_radius=radius,
            loaded_images=imgs,
            adjustments=self.adjustments,
        )
        self.preview_photo_image = ImageTk.PhotoImage(rendered)
        ox = (cw - prev_size[0]) // 2
        oy = (ch - prev_size[1]) // 2
        self.preview_origin = (ox, oy)
        self.preview_canvas.create_image(ox, oy, anchor="nw", image=self.preview_photo_image)

        if self.selected_idx is not None and 0 <= self.selected_idx < len(self.preview_rects):
            x0, y0, x1, y1 = self.preview_rects[self.selected_idx]
            self.preview_canvas.create_rectangle(
                ox + x0, oy + y0, ox + x1, oy + y1, outline="#3B82F6", width=2
            )

    def _export_collage(self) -> None:
        count = len(self.photo_paths)
        if count not in COLLAGE_LAYOUTS:
            messagebox.showwarning("Need 2–4 Photos", "Please add 2, 3, or 4 photos first.")
            return
        try:
            max_kb = float(self.collage_kb_var.get().strip())
            if max_kb <= 50:
                raise ValueError
        except ValueError:
            messagebox.showerror("Invalid Size", "Max Size (KB) must be a number greater than 50.")
            return

        save_path = filedialog.asksaveasfilename(
            title="Save Collage JPG",
            defaultextension=".jpg",
            initialfile=f"collage_{count}_photos.jpg",
            filetypes=[("JPEG Image", "*.jpg")],
        )
        if not save_path:
            return

        layout_key = self.layout_label_to_key[self.layout_var.get()]
        canvas_size = ASPECT_PRESETS[self.aspect_var.get()]
        gap, radius = self._effective_gap_radius()
        bg = BG_COLORS[self.bg_var.get()]
        imgs = [self.loaded_cache[p] for p in self.photo_paths]

        self.export_btn.configure(state="disabled")
        self.export_status.configure(text="Rendering & optimizing...")
        self.update_idletasks()

        try:
            full_img = render_collage(
                self.photo_paths,
                layout_key=layout_key,
                canvas_size=canvas_size,
                gap=gap,
                bg_color=bg,
                corner_radius=radius,
                loaded_images=imgs,
                adjustments=self.adjustments,
            )
            res = save_jpg_under_limit(
                full_img,
                save_path,
                max_bytes=int(max_kb * 1024),
                max_edge=max(canvas_size),
            )
            self.export_status.configure(
                text=f"Saved: {res.output_path.name} ({format_kb(res.final_bytes)}, "
                f"{res.width}×{res.height}, Q={res.quality})"
            )
            messagebox.showinfo(
                "Collage Saved",
                f"Saved to:\n{res.output_path}\n\n"
                f"Size: {format_kb(res.final_bytes)} ({res.width}×{res.height}, Quality {res.quality})",
            )
        except Exception as exc:
            self.export_status.configure(text=f"Error: {exc}")
            messagebox.showerror("Export Failed", str(exc))
        finally:
            self.export_btn.configure(state="normal")


class EventPhotoStudioApp(ctk.CTk):
    """Main application window."""

    def __init__(self) -> None:
        super().__init__()
        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.title("Event Photo Studio — Web Optimizer (<1 MB JPG) & Collage Maker")
        self.geometry("1120x760")
        self.minsize(960, 660)

        self.tabs = ctk.CTkTabview(self)
        self.tabs.pack(fill="both", expand=True, padx=12, pady=10)

        tab_opt = self.tabs.add("Batch Photo Optimizer (< 1 MB)")
        tab_col = self.tabs.add("Collage Maker (2–4 Photos)")

        BatchOptimizerTab(tab_opt).pack(fill="both", expand=True)
        CollageMakerTab(tab_col).pack(fill="both", expand=True)


def main() -> None:
    app = EventPhotoStudioApp()
    app.mainloop()


if __name__ == "__main__":
    main()
