"""Portable job roundtrip, failed open/save, and cutting-distance consent."""
import os,sys,tempfile,json,copy
from datetime import datetime
from pathlib import Path
from unittest import mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import cfrp_router_cam as cam
with tempfile.TemporaryDirectory() as tmp:
    os.environ['CFRP_CAM_LANGUAGE']='en'
    cam.App.executable_dir=lambda self:tmp
    cam.App.appdata_settings_path=lambda self:str(Path(tmp)/'settings.json')
    app=cam.App()
    try:
        app.example();app.vars['array_qty'].set(2);app.toggle_manual_array();app.toggle_manual_array()
        outer=[c for c in app.contours if c.role=='outer']
        outer[0].tabs=[10.0,20.0];outer[0].start_s=6.0;outer[0].outer_cut_order=2;outer[1].outer_cut_order=1
        outer[0].bridges=[((1.,2.),(3.,4.))]
        app.vars['feed'].set(555);app.vars['tool_wear_enabled'].set(False)
        app.start_text.insert('end','\n(TEST START)')
        app.onion_start_text.configure(state='normal');app.onion_start_text.insert('end','(FINISH START)')
        expected=app.job_snapshot();code=cam.generate_gcode(app.contours,app.config())
        path=str(Path(tmp)/'roundtrip.cfrpcam')
        with mock.patch.object(cam,'datetime') as clock, mock.patch.object(cam.filedialog,'asksaveasfilename',return_value=path) as dialog:
            clock.now.return_value=datetime(2026,9,27)
            assert app.save_job()
            assert dialog.call_args.kwargs['initialfile']=='20260927_작업.cfrpcam'
        with mock.patch.object(cam.filedialog,'asksaveasfilename') as dialog:
            assert app.save_job()
            assert not dialog.called
        document=json.loads(Path(path).read_text(encoding='utf-8'))
        # The schema also restores projected pockets without the source STEP.
        pocket=cam.Contour([(0.,0.),(20.,0.),(20.,20.)],role='pocket',operation='pocket',pocket_holes=[[(1.,1.),(2.,1.),(2.,2.)]],pocket_max_depth=1.)
        assert cam.decode_job_value(json.loads(json.dumps(cam.asdict(pocket))),cam.Contour)==pocket
        # Actual pre-V1.45 schema, including nested contour collections.
        legacy=copy.deepcopy(document)
        def strip_provenance(obj):
            if isinstance(obj,dict):
                obj.pop('tabs_auto',None)
                for v in obj.values():strip_provenance(v)
            elif isinstance(obj,list):
                for v in obj:strip_provenance(v)
        strip_provenance(legacy)
        legacy['vars'].pop('inner_tabs_enabled');legacy['vars'].pop('inner_tab_count');legacy['vars'].pop('outer_safe_strategy')
        legacy.pop('tool_distance_warning_enabled')
        legacy_path=Path(tmp)/'legacy.cfrpcam'
        legacy_path.write_text(json.dumps(legacy),encoding='utf-8');legacy_bytes=legacy_path.read_bytes()
        with mock.patch.object(cam.filedialog,'askopenfilename',return_value=str(legacy_path)):
            assert app.open_job()
        assert legacy_path.read_bytes()==legacy_bytes
        assert not app.vars['inner_tabs_enabled'].get() and app.vars['inner_tab_count'].get()==2
        assert app.vars['tool_distance_warning_enabled'].get()
        assert any(c.tabs==[10.0,20.0] for c in app.contours)
        assert all(not c.tabs_auto for c in app.contours)
        invalid=copy.deepcopy(legacy);invalid['state']['contours'][0]['unexpected_field']=1
        try:app.decode_job(invalid)
        except ValueError:pass
        else:raise AssertionError('Unknown fields must remain rejected')
        app.update();app.destroy();app=cam.App();app.vars['feed'].set(999);app.gcode='STALE';app.gcode_signature='STALE'
        with mock.patch.object(cam.filedialog,'askopenfilename',return_value=path):assert app.open_job()
        assert json.loads(app.job_snapshot())==json.loads(expected), [(k,json.loads(expected)[k],json.loads(app.job_snapshot())[k]) for k in json.loads(expected) if json.loads(expected)[k]!=json.loads(app.job_snapshot())[k]]
        assert cam.parse_gcode_moves(cam.generate_gcode(app.contours,app.config()))==cam.parse_gcode_moves(code)
        assert not app.gcode and app.gcode_signature is None
        assert isinstance(app.contours[0].points[0],tuple)
        baseline=app.job_snapshot()
        for mutate in (lambda d:d.update(schema=999),lambda d:d['state']['contours'][0]['points'][0].__setitem__(0,float('nan')),lambda d:d['vars'].__setitem__('feed',-5)):
            bad=copy.deepcopy(document);mutate(bad);Path(path).write_text(json.dumps(bad),encoding='utf-8')
            with mock.patch.object(cam.filedialog,'askopenfilename',return_value=path),mock.patch.object(cam.messagebox,'showerror') as error:
                assert not app.open_job();assert error.called
            assert app.job_snapshot()==baseline
        old_bytes=Path(path).read_bytes()
        with mock.patch.object(cam.os,'replace',side_effect=OSError('test')),mock.patch.object(cam.messagebox,'showerror'):
            assert not app.save_job()
        assert Path(path).read_bytes()==old_bytes
        app.vars['feed'].set(556)
        with mock.patch.object(cam.messagebox,'askyesnocancel',return_value=None):assert not app.confirm_job_replace()
        # Consent gate exercised through the real generation handler, with only distance mocked.
        app.example();app.vars['tool_wear_enabled'].set(False)
        for accepted in (False,True):
            with mock.patch.object(cam,'machining_report',return_value=(18.043,35.)),mock.patch.object(cam.messagebox,'askyesno',return_value=accepted) as consent, mock.patch.object(cam.messagebox,'askokcancel',return_value=True),mock.patch.object(cam.messagebox,'showerror') as error:
                app.make_gcode()
                assert consent.called and consent.call_args.kwargs['default']=='no'
                assert bool(app.gcode)==accepted,(accepted,error.call_args_list)
                assert not error.called,error.call_args_list
                if accepted:assert "TOOL DISTANCE LIMIT OVERRIDE" in app.gcode
        app.vars['tool_distance_warning_enabled'].set(False)
        for distance in (8.5,18.043):
            with mock.patch.object(cam,'machining_report',return_value=(distance,35.)),mock.patch.object(cam.messagebox,'askyesno') as consent,mock.patch.object(cam.messagebox,'askokcancel') as check,mock.patch.object(cam.messagebox,'showerror') as error:
                app.gcode='';app.make_gcode()
                assert app.gcode and "TOOL DISTANCE LIMIT OVERRIDE" not in app.gcode
                assert not consent.called and not check.called and not error.called

        # The toolbar command must keep the old job intact on either cancel path.
        button=next(w for w in app.job_label.master.winfo_children() if w.cget("text")=="New Job")
        app.vars["xy_origin"].set("Selected point")
        app.vars["feed"].set(650.)
        app.push_undo("new-job test")
        before=app.job_document()
        before_code=app.gcode
        profiles=copy.deepcopy(app.profiles)
        app.job_path=""
        assert app.autosave_job()
        autosave=Path(app.autosave_path)
        assert autosave.is_file()
        with mock.patch.object(cam.messagebox,"askyesnocancel",return_value=None):
            button.invoke()
        assert app.job_document()==before and app.gcode==before_code and autosave.exists()
        with mock.patch.object(cam.messagebox,"askyesnocancel",return_value=True), \
             mock.patch.object(cam.filedialog,"asksaveasfilename",return_value=""):
            button.invoke()
        assert app.job_document()==before and app.gcode==before_code and autosave.exists()

        saved=Path(tmp)/"before-new-job.cfrpcam"
        with mock.patch.object(cam.messagebox,"askyesnocancel",return_value=True), \
             mock.patch.object(cam.filedialog,"asksaveasfilename",return_value=str(saved)):
            button.invoke()
        assert json.loads(saved.read_text(encoding="utf-8"))==json.loads(json.dumps(before))
        assert not autosave.exists() and not app.autosave_path
        assert not app.job_path and app.saved_job_snapshot is None
        assert not app.contours and not app.part_objects and not app.order_tree.get_children()
        assert not app.gcode and not app.gcode_parts and app.gcode_signature is None
        assert not app.undo_stack and not app.redo_stack and app.next_object_id==1
        assert not app.nest_active and app.sheet_size is None
        assert app.profiles==profiles and app.vars["feed"].get()==650.
        assert app.start_text.get("1.0","end-1c")==before["codes"]["start_text"]
        assert app.vars["xy_origin"].get()=="Lower-left"
    finally:app.update();app.destroy()
print('JOB_FILE_GUI_OK')
