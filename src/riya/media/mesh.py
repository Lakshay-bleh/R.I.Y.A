"""3D models with trimesh: open STL/OBJ/GLB/PLY/OFF, info, convert, scale, repair, decimate, centre, preview image, measure. Blender (if installed) for formats trimesh cannot do."""

from __future__ import annotations

import shutil
from pathlib import Path

from riya.media.base import MODEL_EXT, MediaError, human, note, out_path, pick, run

NATIVE = {".stl", ".obj", ".glb", ".gltf", ".ply", ".off", ".3mf", ".dae"}
BLENDER_ONLY = {".fbx", ".blend"}


def _trimesh():
    try:
        import trimesh

        return trimesh

    except ImportError as error:
        raise MediaError("3D tools need trimesh: pip install trimesh numpy") from error


class Meshes:
    def _load(self, ref):
        tm = _trimesh()
        path = pick(ref, "model")

        if path.suffix.lower() in BLENDER_ONLY:
            raise MediaError(f"{path.suffix} files need Blender. " + ("Use model.convert to turn it into glb or obj first." if shutil.which("blender") else "Blender is not installed."))

        try:
            loaded = tm.load(str(path), force="mesh")

        except Exception as error:
            raise MediaError(f"I could not open {path.name}: {error}") from error

        if not len(getattr(loaded, "vertices", [])):
            raise MediaError(f"{path.name} has no 3D shape in it.")

        note(path)

        return path, loaded

    def _save(self, mesh, src: Path, tag: str, ext: str | None = None, dest: str | None = None) -> Path:
        out = out_path(src, tag, ext, dest)
        mesh.export(str(out))
        note(out)

        return out

    @staticmethod
    def _units(mesh) -> str:
        return "mm"

    def info(self, path="this") -> dict:
        src, mesh = self._load(path)
        size = [round(float(x), 3) for x in mesh.extents]
        watertight = bool(mesh.is_watertight)
        volume = round(float(mesh.volume), 3) if watertight else None

        try:
            parts = len(mesh.split(only_watertight=False)) if len(mesh.faces) < 200000 else None

        except ImportError:  # trimesh needs scipy or networkx to count separate pieces
            parts = None

        text = (f"{src.name}: {len(mesh.vertices)} vertices, {len(mesh.faces)} faces, {size[0]} x {size[1]} x {size[2]} mm, "
                + (f"volume {volume} mm3 ({round(volume / 1000, 2)} cm3), " if volume is not None else "not watertight (no volume), ")
                + ("closed shape" if watertight else "has holes") + ".")

        return {"path": str(src), "vertices": int(len(mesh.vertices)), "faces": int(len(mesh.faces)), "size_mm": size, "watertight": watertight,
                "volume_mm3": volume, "area_mm2": round(float(mesh.area), 3), "parts": parts, "file_size": human(src.stat().st_size), "summary": text}

    def convert(self, path="this", format="glb", dest="") -> dict:
        ext = "." + format.lower().lstrip(".")
        source = pick(path, "model")

        if source.suffix.lower() in BLENDER_ONLY or ext in BLENDER_ONLY:
            return self._blender_convert(source, ext, dest)

        src, mesh = self._load(path)

        if ext not in NATIVE:
            raise MediaError(f"I can write stl, obj, glb, ply and off, not {format}.")

        out = self._save(mesh, src, "converted", ext, dest or None)

        return self._result(src, out, f"Converted to {format}.")

    def _blender_convert(self, source: Path, ext: str, dest: str):
        blender = shutil.which("blender")

        if not blender:
            raise MediaError("Blender is not installed, and it is needed for .fbx and .blend files (sudo apt install blender).")

        out = out_path(source, "converted", ext, dest or None)
        imp = {".fbx": "bpy.ops.import_scene.fbx(filepath=SRC)", ".obj": "bpy.ops.wm.obj_import(filepath=SRC)", ".stl": "bpy.ops.wm.stl_import(filepath=SRC)",
               ".glb": "bpy.ops.import_scene.gltf(filepath=SRC)", ".blend": "bpy.ops.wm.open_mainfile(filepath=SRC)"}.get(source.suffix.lower())
        exp = {".fbx": "bpy.ops.export_scene.fbx(filepath=OUT)", ".obj": "bpy.ops.wm.obj_export(filepath=OUT)", ".stl": "bpy.ops.wm.stl_export(filepath=OUT)",
               ".glb": "bpy.ops.export_scene.gltf(filepath=OUT)"}.get(ext)

        if not imp or not exp:
            raise MediaError(f"Blender conversion from {source.suffix} to {ext} is not set up.")

        run([blender, "-b", "--python-expr", f"import bpy\nSRC={str(source)!r}\nOUT={str(out)!r}\nbpy.ops.wm.read_factory_settings(use_empty=True)\n{imp}\n{exp}"], 300)

        return self._result(source, out, f"Converted with Blender to {ext}.")

    def _result(self, src, out, what):
        return {"path": str(out), "used": str(src), "size": human(out.stat().st_size), "message": f"{what} Saved as {out.name}; {src.name} is untouched."}

    def scale(self, path="this", factor=None, longest_mm=None, x=None, y=None, z=None, dest="") -> dict:
        src, mesh = self._load(path)
        mesh = mesh.copy()

        if longest_mm:
            factor = float(longest_mm) / float(max(mesh.extents))

        if factor:
            mesh.apply_scale(float(factor))

        elif x or y or z:
            mesh.apply_scale([float(x or 1), float(y or 1), float(z or 1)])

        else:
            raise MediaError("Say how much to scale: a factor like 2, or a longest side in mm.")

        out = self._save(mesh, src, "scaled", None, dest or None)
        size = [round(float(v), 2) for v in mesh.extents]

        return {**self._result(src, out, f"Scaled; it is now {size[0]} x {size[1]} x {size[2]} mm."), "size_mm": size}

    def repair(self, path="this", dest="") -> dict:
        tm = _trimesh()
        src, mesh = self._load(path)
        mesh = mesh.copy()
        before = {"watertight": bool(mesh.is_watertight), "faces": len(mesh.faces)}
        mesh.merge_vertices()
        mesh.update_faces(mesh.nondegenerate_faces())
        mesh.update_faces(mesh.unique_faces())
        mesh.remove_unreferenced_vertices()
        tm.repair.fix_inversion(mesh)
        tm.repair.fix_normals(mesh)
        try:
            tm.repair.fill_holes(mesh)

        except ImportError as error:
            raise MediaError("Filling holes needs the networkx package: pip install networkx") from error

        out = self._save(mesh, src, "repaired", None, dest or None)
        after = bool(mesh.is_watertight)
        said = "Now it is a closed, printable shape." if after else "Some holes are still open (too complex to fill automatically)."

        return {**self._result(src, out, f"Repaired (was {'closed' if before['watertight'] else 'open'}). {said}"), "watertight": after}

    def decimate(self, path="this", faces=None, reduce_percent=50, dest="") -> dict:
        """Fewer triangles: give the face count to keep, or the percent to remove."""

        src, mesh = self._load(path)
        target = int(faces) if faces else max(4, int(len(mesh.faces) * (100 - float(reduce_percent)) / 100))

        try:
            small = mesh.simplify_quadric_decimation(face_count=target)

        except Exception as error:
            raise MediaError(f"Simplifying needs the fast-simplification package: pip install fast-simplification ({error})") from error

        out = self._save(small, src, "light", None, dest or None)

        return self._result(src, out, f"Simplified from {len(mesh.faces)} to {len(small.faces)} faces.") | {"faces": int(len(small.faces))}

    def centre(self, path="this", dest="") -> dict:
        src, mesh = self._load(path)
        mesh = mesh.copy()
        mesh.apply_translation(-mesh.bounds.mean(axis=0))
        out = self._save(mesh, src, "centred", None, dest or None)

        return self._result(src, out, "Moved the middle of the model to the origin.")

    def measure(self, path="this", point_a=None, point_b=None) -> dict:
        src, mesh = self._load(path)
        size = [round(float(x), 3) for x in mesh.extents]
        result = {"path": str(src), "width_mm": size[0], "depth_mm": size[1], "height_mm": size[2], "area_mm2": round(float(mesh.area), 2),
                  "centre_of_mass": [round(float(v), 2) for v in mesh.center_mass] if mesh.is_watertight else None}

        if point_a and point_b:
            import numpy as np

            result["distance_mm"] = round(float(np.linalg.norm(np.array(point_a, float) - np.array(point_b, float))), 3)

        result["summary"] = f"{src.name} is {size[0]} wide, {size[1]} deep and {size[2]} tall (mm)." + (f" Distance: {result['distance_mm']} mm." if "distance_mm" in result else "")

        return result

    def preview(self, path="this", dest="", size=800) -> dict:
        """A picture of the model: pyrender if it is installed, otherwise a shaded matplotlib projection."""

        src, mesh = self._load(path)
        out = out_path(src, "preview", ".png", dest or None)
        faces = mesh.faces

        if len(faces) > 30000:
            try:
                mesh = mesh.simplify_quadric_decimation(face_count=30000)
                faces = mesh.faces

            except Exception:
                pass

        try:
            import matplotlib

            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            import numpy as np
            from mpl_toolkits.mplot3d.art3d import Poly3DCollection

        except ImportError as error:
            raise MediaError("Previews need matplotlib: pip install matplotlib") from error

        tri = mesh.vertices[faces]
        normals = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        length = np.linalg.norm(normals, axis=1)
        length[length == 0] = 1
        normals = normals / length[:, None]
        light = np.array([0.4, -0.5, 0.75])
        light /= np.linalg.norm(light)
        shade = 0.35 + 0.65 * np.clip(normals @ light, 0, 1)
        colours = np.stack([shade * 0.35, shade * 0.6, shade * 0.95, np.ones_like(shade)], axis=1)
        fig = plt.figure(figsize=(size / 100, size / 100), dpi=100)
        axes = fig.add_subplot(111, projection="3d")
        axes.add_collection3d(Poly3DCollection(tri, facecolors=colours, edgecolor="none"))
        lo, hi = mesh.bounds
        mid, half = (lo + hi) / 2, float(max(hi - lo)) / 2 or 1
        axes.set_xlim(mid[0] - half, mid[0] + half)
        axes.set_ylim(mid[1] - half, mid[1] + half)
        axes.set_zlim(mid[2] - half, mid[2] + half)
        axes.set_box_aspect((1, 1, 1))
        axes.view_init(elev=22, azim=-55)
        axes.set_axis_off()
        fig.savefig(out, bbox_inches="tight", pad_inches=0.05, facecolor="white")
        plt.close(fig)
        note(out)

        return {"path": str(out), "used": str(src), "message": f"Preview picture saved as {out.name}."}
