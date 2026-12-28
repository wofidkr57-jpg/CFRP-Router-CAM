"""Check STEP CPU rendering and picking when the GPU presents no image."""
import copy
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cfrp_router_cam as cam
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer


with tempfile.TemporaryDirectory() as temporary:
    path = str(Path(temporary) / "test_plate.step")
    writer = STEPControl_Writer()
    assert writer.Transfer(BRepPrimAPI_MakeBox(40.0, 30.0, 2.0).Shape(), STEPControl_AsIs) == IFSelect_RetDone
    assert writer.Write(path) == IFSelect_RetDone
    root = cam.tk.Tk()
    root.withdraw()
    failures = []
    root.report_callback_exception = lambda exc, value, tb: failures.append(str(value))
    try:
        for scenario in ("manual", "automatic"):
            model = cam.load_step_model(path)
            accepted = mock.Mock()
            native = mock.Mock()
            params = {"return_value": native} if scenario == "manual" else {"side_effect": RuntimeError("test OpenGL failure")}
            with mock.patch.object(cam, "OcctNativeStepView", **params):
                dialog = cam.StepSetupDialog(root, model, accepted)
                dialog.update()
                if scenario == "manual":
                    assert dialog.native_view is native
                    assert not dialog.compatibility_button.instate(["disabled"])
                    original_canvas = dialog.canvas
                    top_face = next(i for i, face in enumerate(model.faces) if face.normal[2] > 0.999)
                    dialog.select_face(top_face)
                    dialog.align_face()
                    dialog.apply_preset()
                    aligned_matrix = copy.deepcopy(model.matrix)
                    dialog.compatibility_button.invoke()
                    native.close.assert_called_once_with()
                    assert dialog.canvas is not original_canvas
                    assert not original_canvas.winfo_exists()
                    assert dialog.active_face_indices() == [top_face]
                    assert dialog.face_aligned and dialog.work_origin_set
                    assert model.matrix == aligned_matrix
                else:
                    assert "test OpenGL failure" in dialog.native_error
                assert dialog.native_view is None and not dialog.native_pending
                assert dialog.compatibility_button.instate(["disabled"])
                assert not dialog.native_prime_jobs
                dialog.mode.set("face")
                dialog.set_view(0, 0)
                dialog.update()
                assert dialog.canvas.find_all() and dialog.pick_faces
                dialog.pick_at(SimpleNamespace(x=max(dialog.canvas.winfo_width(), 100) / 2,
                                               y=max(dialog.canvas.winfo_height(), 100) / 2, state=0))
                assert dialog.selected_face is not None
                dialog.align_face()
                dialog.apply_preset()
                with mock.patch.object(cam.messagebox, "showinfo"), mock.patch.object(cam.messagebox, "showerror") as error:
                    dialog.commit()
                    error.assert_not_called()
                assert not dialog.winfo_exists()
                contours, _, _, _, stock, _, _ = accepted.call_args.args
                assert len(contours) == 1 and abs(stock - 2.0) < 1e-6
        assert not failures, failures
    finally:
        root.destroy()

print("STEP_COMPATIBILITY_GUI_OK")