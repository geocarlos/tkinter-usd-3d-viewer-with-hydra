import os
import tkinter as tk
from tkinter import filedialog, messagebox

from pxr import Usd

import animations
import implicit_surfaces
import settings
import variants
from viewport import USDGLViewport


class USDViewerTk(tk.Tk):
    def __init__(self, width=800, height=700):
        super().__init__()
        self.title("Tkinter USD 3D Viewer")
        self.geometry(f"{width}x{height}")

        self.settings = settings.load()
        quality = self.settings.get("tessellation_quality", implicit_surfaces.DEFAULT_QUALITY)
        if quality not in implicit_surfaces.QUALITY_PRESETS:
            quality = implicit_surfaces.DEFAULT_QUALITY
        # Without this, the viewport's own requested size (below) plus the
        # toolbar/playback/status rows can exceed a hand-shrunk window, and
        # Tk collapses whichever packed row loses out to 1x1 -- invisible,
        # not just small -- rather than shrinking everything proportionally.
        self.minsize(width, height)

        self.open_bar = tk.Frame(self)
        self.open_bar.pack(side=tk.TOP, pady=5)

        self.lbl_filename = tk.Label(self.open_bar, text="")
        self.lbl_filename.pack(side=tk.LEFT, padx=(0, 8))

        self.toolbar = tk.Frame(self)
        self.toolbar.pack(side=tk.TOP, fill=tk.X, padx=5, pady=(0, 5))

        self.btn_open = tk.Button(self.toolbar, text="Open USD File", command=self.load_file)
        self.btn_open.pack(side=tk.RIGHT)

        tk.Label(self.toolbar, text="Shading:").pack(side=tk.LEFT)
        self.shading_var = tk.StringVar(value="Shaded")
        self.shading_menu = tk.OptionMenu(self.toolbar, self.shading_var,
                                           "Shaded", "Solid", "Wireframe", "Normals",
                                           command=self.on_shading_changed)
        self.shading_menu.pack(side=tk.LEFT, padx=(2, 10))

        self.btn_reset_view = tk.Button(self.toolbar, text="Reset View", command=self.reset_view)
        self.btn_reset_view.pack(side=tk.LEFT, padx=(0, 10))

        self.show_bbox_var = tk.BooleanVar(value=False)
        self.chk_bbox = tk.Checkbutton(self.toolbar, text="Bounding Box",
                                        variable=self.show_bbox_var, command=self.on_bbox_toggled)
        self.chk_bbox.pack(side=tk.LEFT, padx=(0, 10))

        self.show_grid_var = tk.BooleanVar(value=True)
        self.chk_grid = tk.Checkbutton(self.toolbar, text="Grid",
                                        variable=self.show_grid_var, command=self.on_grid_toggled)
        self.chk_grid.pack(side=tk.LEFT, padx=(0, 10))

        tk.Label(self.toolbar, text="Background:").pack(side=tk.LEFT)
        self.background_var = tk.StringVar(value="Black")
        self.background_menu = tk.OptionMenu(self.toolbar, self.background_var,
                                              "Black", "Gray", "Sky", "Foggy",
                                              command=self.on_background_changed)
        self.background_menu.pack(side=tk.LEFT, padx=(2, 10))

        tk.Label(self.toolbar, text="Quality:").pack(side=tk.LEFT)
        self.quality_var = tk.StringVar(value=quality)
        self.quality_menu = tk.OptionMenu(self.toolbar, self.quality_var,
                                           *implicit_surfaces.QUALITY_PRESETS.keys(),
                                           command=self.on_quality_changed)
        self.quality_menu.pack(side=tk.LEFT, padx=(2, 0))

        # One dropdown per animation choice and variant set of the open stage;
        # only packed (between the toolbar and the viewport) while there is
        # something to pick.
        self.variant_bar = tk.Frame(self)

        # No explicit width/height here -- pack(fill=BOTH, expand=True) sizes
        # the viewport from whatever room remains after the rows above/below
        # claim their own natural size. Requesting the *window's* full size
        # for the viewport too (as before) starves those rows of space.
        self.viewport = USDGLViewport(self)
        self.viewport.pack(fill=tk.BOTH, expand=True)
        self.viewport.set_tessellation_segments(implicit_surfaces.QUALITY_PRESETS[quality])

        self.playback = tk.Frame(self)
        self.playback.pack(side=tk.BOTTOM, fill=tk.X, padx=5, pady=2)

        self.btn_play = tk.Button(self.playback, text="Play", width=6,
                                   command=self.toggle_play, state=tk.DISABLED)
        self.btn_play.pack(side=tk.LEFT)

        self.time_var = tk.DoubleVar(value=0.0)
        self.time_slider = tk.Scale(self.playback, orient=tk.HORIZONTAL,
                                     from_=0.0, to=0.0, showvalue=False,
                                     variable=self.time_var, command=self.on_scrub,
                                     state=tk.DISABLED)
        self.time_slider.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)

        self.status = tk.Label(self, text="No file loaded", anchor=tk.W)
        self.status.pack(side=tk.BOTTOM, fill=tk.X, padx=5, pady=2)

        self.stage = None
        self.stage_path = None
        self.stage_mtime = None
        self.animation_choices = {}  # binder path -> animation path picked by the user
        self.playing = False
        self.fps = 24.0
        self._play_job = None

        self.after(1000, self._check_hot_reload)
        self.after_idle(self._apply_dynamic_minsize)

    def _apply_dynamic_minsize(self):
        """The minsize(width, height) call above only exists to stop Tk from
        collapsing a packed row to 1x1 during the very first layout pass;
        pinning it forever to the launch size means the window could never
        be shrunk smaller than that again. Once that first layout has
        actually happened (after_idle fires after it), replace it with the
        real minimum: the widest toolbar-ish row's natural width, plus every
        non-viewport row's natural height, leaving the viewport itself a
        small but usable minimum."""
        self.update_idletasks()
        variant_bar_shown = bool(self.variant_bar.winfo_manager())
        min_width = max(self.open_bar.winfo_reqwidth(), self.toolbar.winfo_reqwidth(),
                         self.variant_bar.winfo_reqwidth() if variant_bar_shown else 0,
                         self.playback.winfo_reqwidth(), self.status.winfo_reqwidth())
        min_height = (self.open_bar.winfo_reqheight() + self.toolbar.winfo_reqheight() +
                      self.playback.winfo_reqheight() + self.status.winfo_reqheight() +
                      (self.variant_bar.winfo_reqheight() if variant_bar_shown else 0))
        self.minsize(max(min_width, 200), min_height + 150)

    def _check_hot_reload(self):
        if self.stage_path:
            try:
                mtime = os.path.getmtime(self.stage_path)
            except OSError:
                mtime = self.stage_mtime
            if mtime != self.stage_mtime:
                self._reload_current_file(mtime)
        self.after(1000, self._check_hot_reload)

    def _reload_current_file(self, mtime):
        # Usd.Stage.Open() on a path that's already loaded returns the cached
        # in-memory layer, not a fresh read from disk -- Reload() is the actual
        # API for picking up on-disk changes to a layer that's already open.
        #
        # Advance stage_mtime unconditionally (success or failure) so a save
        # that fails to load is not retried every second until a *different*
        # save changes the mtime again -- and so a subsequent good save (a
        # new mtime) is always re-checked regardless of what happened here.
        self.stage_mtime = mtime
        try:
            self.stage.Reload()
        except Exception as exc:
            print(f"Hot-reload skipped for {self.stage_path}: {exc}")
            self.status.config(text=f"Hot-reload failed for {os.path.basename(self.stage_path)}: {exc}")
            return  # syntax error mid-save; keep showing the last good version and retry on the next save

        self._apply_animation_choices()
        self._refresh_variant_bar()
        if self._safe_set_time(self._update_playback_range(self.viewport.time_code), force=True):
            self.status.config(text=f"Hot-reloaded: {os.path.basename(self.stage_path)}")

    def _safe_set_time(self, time_code, force=False):
        """viewport.set_time() can raise if the stage's current content is
        broken -- e.g. Reload() succeeded but a value USD couldn't parse
        cleanly came back as an UnregisteredValue placeholder. Never let that
        escape into a recurring after() callback, or the callback chain dies
        silently; on failure the last successfully rendered geometry just
        stays on screen."""
        try:
            self.viewport.set_time(self.stage, time_code, force=force)
            return True
        except Exception as exc:
            print(f"Failed to refresh viewport for {self.stage_path}: {exc}")
            self.status.config(text=f"Failed to update view: {exc}")
            return False

    def on_shading_changed(self, mode):
        self.viewport.shading_mode = mode
        self.viewport.tkExpose(None)

    def on_quality_changed(self, mode):
        self.viewport.set_tessellation_segments(implicit_surfaces.QUALITY_PRESETS[mode])
        self.settings["tessellation_quality"] = mode
        settings.save(self.settings)

    def on_bbox_toggled(self):
        self.viewport.show_bbox = self.show_bbox_var.get()
        self.viewport.tkExpose(None)

    def on_grid_toggled(self):
        self.viewport.show_grid = self.show_grid_var.get()
        self.viewport.tkExpose(None)

    def on_background_changed(self, mode):
        self.viewport.background_mode = mode
        self.viewport.tkExpose(None)

    def reset_view(self):
        self.viewport.frame_camera_on_geometry()
        self.viewport.tkExpose(None)

    def load_file(self):
        file_path = filedialog.askopenfilename(
            filetypes=[("USD Files", "*.usd *.usda *.usdc *.usdz")]
        )
        if file_path:
            self.open_path(file_path)

    def open_path(self, file_path):
        """Open a USD file from the dialog, the command line or Explorer. On
        failure, whatever was open before stays open."""
        file_path = os.path.abspath(file_path)
        self.stop_playback()
        try:
            if not os.path.isfile(file_path):
                raise FileNotFoundError("The file does not exist.")
            new_stage = Usd.Stage.Open(file_path)
        except Exception as exc:  # Tf.ErrorException for unreadable/invalid USD
            self.status.config(text=f"Failed to open: {file_path}")
            # The app usually runs without a console, so say why in a dialog.
            # Tf errors carry the readable part in .commentary; str() adds C++ traces.
            reason = "\n".join(getattr(arg, "commentary", "") for arg in exc.args).strip() or str(exc)
            messagebox.showerror("Can't open USD file", f"{file_path}\n\n{reason}", parent=self)
            return

        self.stage = new_stage
        self.stage_path = file_path
        self.stage_mtime = os.path.getmtime(file_path)

        filename = os.path.basename(file_path)
        self.title(f"Tkinter USD 3D Viewer | {filename}")
        self.lbl_filename.config(text=filename)
        self.btn_open.config(text="Open Another USD File")

        self.animation_choices = {}
        self.fps = self.stage.GetFramesPerSecond() or 24.0
        initial_time = self._update_playback_range()
        self._refresh_variant_bar()
        self.viewport.load_stage(self.stage, initial_time)

        if self.viewport.bbox_min is None:
            self.status.config(text="Opened, but found no geometry to render")
        else:
            self.status.config(text=f"Rendered {filename}")

    def _refresh_variant_bar(self):
        for child in self.variant_bar.winfo_children():
            child.destroy()
        variant_choices = variants.list_choices(self.stage)
        # An animation variant set is the animation dropdown; rebinding on top
        # of it would override whatever it selects.
        variant_choices.sort(key=lambda choice: choice[0] not in animations.VARIANT_SET_NAMES)
        dropdowns = [("Animation" if name in animations.VARIANT_SET_NAMES else name, options, selection,
                      lambda option, name=name: self.on_variant_changed(name, option))
                     for name, options, selection in variant_choices]
        if not self._has_animation_variant_set():
            dropdowns = [(label, list(options), current,
                          lambda option, binder=binder, options=options:
                              self.on_animation_changed(binder, options[option]))
                         for label, binder, options, current in animations.list_choices(self.stage)
                         ] + dropdowns
        for label, options, selection, on_select in dropdowns:
            tk.Label(self.variant_bar, text=f"{label}:").pack(side=tk.LEFT)
            var = tk.StringVar(value=selection or "(none)")
            menu = tk.OptionMenu(self.variant_bar, var, *options, command=on_select)
            menu.pack(side=tk.LEFT, padx=(2, 10))
        if dropdowns:
            self.variant_bar.pack(side=tk.TOP, fill=tk.X, padx=5, pady=(0, 5), before=self.viewport)
        else:
            self.variant_bar.pack_forget()
        self.after_idle(self._apply_dynamic_minsize)

    def on_variant_changed(self, set_name, option):
        is_animation = set_name in animations.VARIANT_SET_NAMES
        variants.select(self.stage, set_name, option)
        self._apply_animation_choices()
        # A new animation starts from its beginning, seen from the same spot.
        time_code = self._update_playback_range(None if is_animation else self.viewport.time_code)
        self.viewport.load_stage(self.stage, time_code, keep_camera_if_same_bounds=not is_animation,
                                 keep_camera=is_animation)
        self.status.config(text=f"{'Animation' if is_animation else f'Variant {set_name}'}: {option}")
        # A variant can bring its own nested sets. Deferred because this runs
        # inside the callback of a menu the refresh destroys.
        self.after_idle(self._refresh_variant_bar)

    def on_animation_changed(self, binder_path, animation_path):
        self.animation_choices[binder_path] = animation_path
        self._apply_animation_choices()
        time_code = self._update_playback_range()
        self.viewport.reload_animation(time_code)
        self.status.config(text=f"Animation: {animation_path.name}")

    def _apply_animation_choices(self):
        for binder_path, animation_path in self.animation_choices.items():
            animations.select(self.stage, binder_path, animation_path)

    def _has_animation_variant_set(self):
        return any(name in animations.VARIANT_SET_NAMES for name, _, _ in variants.list_choices(self.stage))

    def _update_playback_range(self, time_code=None):
        """Fit the slider to the current animation. Returns the time code to
        show: `time_code` kept inside the range, or the start without one."""
        bounds = animations.time_range(self.stage, self._has_animation_variant_set())
        if bounds is None and self.stage.HasAuthoredTimeCodeRange():
            bounds = (self.stage.GetStartTimeCode(), self.stage.GetEndTimeCode())
        start, end = bounds or (0.0, 0.0)

        value = start
        if time_code is not None and not time_code.IsDefault():
            value = min(max(time_code.GetValue(), start), end)

        state = tk.NORMAL if bounds else tk.DISABLED
        if not bounds:
            self.stop_playback()
        self.time_slider.config(from_=start, to=end, state=tk.NORMAL)
        self.time_var.set(value)
        self.time_slider.config(state=state)
        self.btn_play.config(state=state)
        return Usd.TimeCode(value) if bounds else Usd.TimeCode.Default()

    def on_scrub(self, value):
        if self.stage is None:
            return
        self._safe_set_time(Usd.TimeCode(float(value)))

    def toggle_play(self):
        if self.playing:
            self.stop_playback()
        else:
            self.playing = True
            self.btn_play.config(text="Pause")
            self._tick()

    def stop_playback(self):
        self.playing = False
        self.btn_play.config(text="Play")
        if self._play_job is not None:
            self.after_cancel(self._play_job)
            self._play_job = None

    def _tick(self):
        if not self.playing or self.stage is None:
            return

        start = self.time_slider.cget("from")
        end = self.time_slider.cget("to")
        next_time = self.time_var.get() + 1.0
        if next_time > end:
            next_time = start

        self.time_var.set(next_time)
        self._safe_set_time(Usd.TimeCode(next_time))
        self._play_job = self.after(max(1, int(1000 / self.fps)), self._tick)
